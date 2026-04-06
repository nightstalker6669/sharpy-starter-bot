import sub_module

from sc2.data import Race
from sc2.position import Point2
from sharpy.plans import BuildOrder

from terranbot.builds import TerranBuildRegistry
from terranbot.layout import build_layout_profile, partition_production_slots, validate_layout_profile
from terranbot.memory import CombatBias, MemoryBias, ProductionBias, ScoutBias
from terranbot.strategy import (
    CombatController,
    CombatPosture,
    DropController,
    DropDirective,
    DropMission,
    DropPhase,
    DropTargetKind,
    EnemyTechProfile,
    HarassDirective,
    IntelController,
    ProductionController,
    ScoutDirective,
    TerranBuildId,
    TerranLayoutProfile,
    TerranPhase,
    ThreatEvidence,
    ThreatEvidenceKind,
    ThreatState,
    TransitionDecision,
    TvPAirBranch,
    TvPPlan,
    TvZPlan,
    build_label,
    choose_opening,
    choose_transition,
    default_opening_for_race,
    muta_safety_ready,
    phase_for_time,
    prefer_bio_mines,
    should_force_attack,
    should_hold_wall,
    should_release_builder,
    tvp_air_branch,
    tvp_detection_ready,
)


def evaluate_drop(**overrides):
    controller = DropController()
    params = dict(
        current_mission=DropMission(),
        enemy_race=Race.Zerg,
        active_build=TerranBuildId.BIO,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.ECONOMIC,
        combat_posture=CombatPosture.STABILIZE,
        profile=EnemyTechProfile(enemy_race=Race.Zerg, enemy_expansions=3),
        now=420,
        total_marines=28,
        frontline_units=24,
        free_marines=12,
        ready_medivacs=1,
        home_under_attack=False,
        muta_safety_ready=True,
        main_staleness=20,
        third_staleness=20,
        outer_staleness=999,
        attacking_units=0,
        memory_bias=MemoryBias(),
    )
    params.update(overrides)
    return controller.evaluate(**params)


def test_default_opening_by_race():
    assert default_opening_for_race(Race.Zerg) == TerranBuildId.HELLION_BANSHEE
    assert default_opening_for_race(Race.Protoss) == TerranBuildId.AIR
    assert default_opening_for_race(Race.Terran) == TerranBuildId.AIR


def test_choose_opening_keeps_tvp_air_identity_under_live_pressure():
    profile = EnemyTechProfile(enemy_race=Race.Protoss, proxy=True, early_pressure=True)
    assert choose_opening(TerranBuildId.AIR, profile) == TerranBuildId.AIR


def test_choose_opening_falls_back_to_two_one_one_on_early_zerg_rush():
    profile = EnemyTechProfile(enemy_race=Race.Zerg, early_pressure=True, one_base_all_in=True, tvz_plan=TvZPlan.ROACH_BUST)
    assert choose_opening(TerranBuildId.HELLION_BANSHEE, profile) == TerranBuildId.TWO_ONE_ONE


def test_choose_opening_uses_memory_bias_when_live_profile_is_still_neutral():
    profile = EnemyTechProfile(enemy_race=Race.Zerg)
    memory_bias = MemoryBias(source="opponent", confidence=0.5, opening_override=TerranBuildId.TWO_ONE_ONE)
    assert choose_opening(TerranBuildId.HELLION_BANSHEE, profile, memory_bias) == TerranBuildId.TWO_ONE_ONE


def test_choose_opening_keeps_live_evidence_priority_over_memory_bias():
    profile = EnemyTechProfile(enemy_race=Race.Terran, proxy=True, early_pressure=True)
    memory_bias = MemoryBias(source="matchup", confidence=0.7, opening_override=TerranBuildId.AIR)
    assert choose_opening(TerranBuildId.AIR, profile, memory_bias) == TerranBuildId.BIO


def test_choose_opening_no_longer_auto_selects_cc_first():
    profile = EnemyTechProfile(enemy_race=Race.Terran, fast_expand=True, enemy_expansions=2)
    assert choose_opening(TerranBuildId.AIR, profile) == TerranBuildId.AIR


def test_choose_transition_uses_bio_mines_for_tvp_and_reactive_cases():
    assert (
        choose_transition(TerranBuildId.HELLION_BANSHEE, EnemyTechProfile(enemy_race=Race.Zerg))
        == TransitionDecision.BIO
    )
    assert choose_transition(TerranBuildId.AIR, EnemyTechProfile(enemy_race=Race.Protoss)) == TransitionDecision.BIO_MINES
    assert choose_transition(TerranBuildId.TWO_ONE_ONE, EnemyTechProfile(enemy_race=Race.Zerg)) == TransitionDecision.BIO
    assert choose_transition(TerranBuildId.CC_FIRST, EnemyTechProfile(enemy_race=Race.Terran)) == TransitionDecision.BIO


def test_tvp_air_branch_uses_raven_for_unresolved_oracle_and_dt_paths():
    assert tvp_air_branch(EnemyTechProfile(enemy_race=Race.Protoss, unresolved_tech=True)) == TvPAirBranch.BANSHEE_RAVEN
    assert tvp_air_branch(EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.ORACLE_OPENING)) == TvPAirBranch.BANSHEE_RAVEN
    assert tvp_air_branch(EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.DARK_TEMPLAR)) == TvPAirBranch.BANSHEE_RAVEN
    assert tvp_air_branch(EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.SKYTOSS_PIVOT, fast_air=True)) == TvPAirBranch.BANSHEE_RAVEN
    assert tvp_air_branch(EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.FAST_THIRD)) == TvPAirBranch.DOUBLE_BANSHEE


def test_prefer_bio_mines_defaults_tvp_and_reacts_in_tvz():
    assert prefer_bio_mines(EnemyTechProfile(enemy_race=Race.Protoss), TerranPhase.TRANSITION_WINDOW) is True
    assert prefer_bio_mines(
        EnemyTechProfile(enemy_race=Race.Zerg, tvz_plan=TvZPlan.LING_FLOOD),
        TerranPhase.TRANSITION_WINDOW,
    ) is True
    assert prefer_bio_mines(EnemyTechProfile(enemy_race=Race.Zerg), TerranPhase.TRANSITION_WINDOW) is False


def test_phase_boundaries_match_transition_window():
    assert phase_for_time(60).value == "opening"
    assert phase_for_time(5 * 60).value == "transition_window"
    assert phase_for_time(8 * 60).value == "midgame"


def test_force_attack_overrides_defensive_posture_when_maxed():
    assert should_force_attack(ThreatState.DEFENSIVE, 190) is True
    assert should_force_attack(ThreatState.EMERGENCY, 190) is False


def test_hold_wall_releases_once_defense_reaches_midgame_supply():
    assert should_hold_wall(ThreatState.DEFENSIVE, TerranPhase.OPENING, 90) is True
    assert should_hold_wall(ThreatState.DEFENSIVE, TerranPhase.MIDGAME, 150) is False


def test_should_release_builder_for_idle_non_constructing_scv():
    assert should_release_builder(is_constructing=False, has_orders=False) is True
    assert should_release_builder(is_constructing=True, has_orders=False) is False
    assert should_release_builder(is_constructing=False, has_orders=True) is False


def test_intel_controller_expires_evidence_on_time():
    controller = IntelController()
    controller.observe(ThreatEvidenceKind.POOL_FIRST, 60, 45, "Pool-first pressure")

    assert controller.has(ThreatEvidenceKind.POOL_FIRST, 80) is True
    controller.expire(120)
    assert controller.has(ThreatEvidenceKind.POOL_FIRST, 120) is False


def test_intel_controller_classifies_tvz_with_evidence_precedence():
    controller = IntelController()
    controller.observe(ThreatEvidenceKind.GREEDY_HATCH, 70, 90, "Greedy hatch confirmed")
    assert controller.tvz_plan(80) == TvZPlan.GREEDY_HATCH

    controller.observe(ThreatEvidenceKind.ROACH_BUST, 90, 90, "Roach bust confirmed")
    assert controller.tvz_plan(100) == TvZPlan.ROACH_BUST

    controller.observe(ThreatEvidenceKind.PRE_SPIRE_SUSPECTED, 110, 60, "Pre-spire suspicion")
    assert controller.tvz_plan(120) == TvZPlan.ROACH_BUST

    controller.observe(ThreatEvidenceKind.SPIRE_MUTA, 120, 90, "Spire or muta confirmed")
    assert controller.tvz_plan(130) == TvZPlan.SPIRE_MUTA


def test_intel_controller_pre_spire_suspicion_expires_on_time():
    controller = IntelController()
    controller.observe(ThreatEvidenceKind.PRE_SPIRE_SUSPECTED, 300, 50, "Pre-spire suspicion")
    assert controller.tvz_plan(330) == TvZPlan.PRE_SPIRE_SUSPECTED
    controller.expire(351)
    assert controller.tvz_plan(351) == TvZPlan.UNKNOWN


def test_intel_controller_uses_explicit_zerg_scout_directives():
    controller = IntelController()
    assert (
        controller.scout_directive(
            enemy_race=Race.Zerg,
            phase=TerranPhase.MIDGAME,
            now=300,
            supply_used=90,
            main_staleness=20,
            natural_staleness=10,
            third_staleness=55,
            hidden_staleness=30,
        )
        == ScoutDirective.THIRD_CHECK
    )

    assert (
        controller.scout_directive(
            enemy_race=Race.Zerg,
            phase=TerranPhase.MIDGAME,
            now=320,
            supply_used=90,
            main_staleness=40,
            natural_staleness=10,
            third_staleness=15,
            hidden_staleness=20,
        )
        == ScoutDirective.TECH_PATH_CHECK
    )

    controller.observe(ThreatEvidenceKind.LAIR_TECH, 300, 120, "Lair tech confirmed")
    assert (
        controller.scout_directive(
            enemy_race=Race.Zerg,
            phase=TerranPhase.MIDGAME,
            now=320,
            supply_used=110,
            main_staleness=70,
            natural_staleness=10,
            third_staleness=15,
            hidden_staleness=20,
        )
        == ScoutDirective.TECH_PATH_CHECK
    )


def test_intel_controller_advances_tech_scout_from_memory_bias_before_live_resolution():
    controller = IntelController()
    directive = controller.scout_directive(
        enemy_race=Race.Zerg,
        phase=TerranPhase.MIDGAME,
        now=250,
        supply_used=85,
        main_staleness=26,
        natural_staleness=12,
        third_staleness=15,
        hidden_staleness=20,
        scout_bias=ScoutBias(tech_path_early=True, scan_bank_early=True, reason="muta history"),
    )
    assert directive == ScoutDirective.TECH_PATH_CHECK


def test_intel_controller_uses_greed_bias_for_earlier_third_checks():
    controller = IntelController()
    directive = controller.scout_directive(
        enemy_race=Race.Zerg,
        phase=TerranPhase.MIDGAME,
        now=280,
        supply_used=90,
        main_staleness=18,
        natural_staleness=10,
        third_staleness=26,
        hidden_staleness=20,
        scout_bias=ScoutBias(greed_watch=True, reason="greedy history"),
    )
    assert directive == ScoutDirective.THIRD_CHECK


def test_intel_controller_keeps_live_tech_evidence_priority_over_memory_scout_bias():
    controller = IntelController()
    controller.observe(ThreatEvidenceKind.LAIR_TECH, 280, 90, "Lair tech confirmed")
    directive = controller.scout_directive(
        enemy_race=Race.Zerg,
        phase=TerranPhase.MIDGAME,
        now=300,
        supply_used=90,
        main_staleness=10,
        natural_staleness=50,
        third_staleness=80,
        hidden_staleness=90,
        scout_bias=ScoutBias(greed_watch=True, pressure_watch=True, reason="mixed history"),
    )
    assert directive == ScoutDirective.TECH_PATH_CHECK


def test_intel_controller_classifies_tvp_plan_with_threat_precedence():
    controller = IntelController()
    controller.observe(ThreatEvidenceKind.FAST_THIRD, 180, 120, "Fast Protoss third confirmed")
    assert controller.tvp_plan(220) == TvPPlan.FAST_THIRD

    controller.observe(ThreatEvidenceKind.ORACLE_OPENING, 220, 120, "Oracle opening confirmed")
    assert controller.tvp_plan(250) == TvPPlan.ORACLE_OPENING

    controller.observe(ThreatEvidenceKind.DARK_TEMPLAR, 250, 120, "Dark templar tech confirmed")
    assert controller.tvp_plan(280) == TvPPlan.DARK_TEMPLAR


def test_intel_controller_prioritizes_skytoss_pivot_over_earlier_oracle_label():
    controller = IntelController()
    controller.observe(ThreatEvidenceKind.ORACLE_OPENING, 220, 120, "Oracle opening confirmed")
    controller.observe(ThreatEvidenceKind.SKYTOSS_PIVOT, 260, 180, "Skytoss pivot confirmed")

    assert controller.tvp_plan(300) == TvPPlan.SKYTOSS_PIVOT


def test_intel_controller_biases_tvp_scouting_to_main_tech_when_unresolved():
    controller = IntelController()
    controller.observe(ThreatEvidenceKind.UNRESOLVED_TECH, 260, 45, "Protoss tech unresolved")
    directive = controller.scout_directive(
        enemy_race=Race.Protoss,
        phase=TerranPhase.MIDGAME,
        now=280,
        supply_used=84,
        main_staleness=24,
        natural_staleness=8,
        third_staleness=40,
        hidden_staleness=20,
    )
    assert directive == ScoutDirective.TECH_PATH_CHECK


def test_combat_controller_moves_out_on_two_one_one_medivac_window():
    controller = CombatController()
    decision = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO,
        opening_build=TerranBuildId.TWO_ONE_ONE,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.ECONOMIC,
        profile=EnemyTechProfile(enemy_race=Race.Zerg),
        supply_used=92,
        frontline_units=16,
        marine_count=16,
        hellion_count=0,
        banshee_count=0,
        medivac_count=2,
        engineering_bays_ready=0,
        missile_turrets_ready=0,
        stim_started=True,
        stim_ready=False,
        attacking_units=0,
    )

    assert decision.posture == CombatPosture.MOVE_OUT
    assert decision.should_attack is True


def test_combat_controller_holds_wall_in_emergency():
    controller = CombatController()
    decision = controller.evaluate(
        previous_posture=CombatPosture.PRESSURE,
        active_build=TerranBuildId.BIO,
        opening_build=TerranBuildId.TWO_ONE_ONE,
        phase=TerranPhase.OPENING,
        threat_state=ThreatState.EMERGENCY,
        profile=EnemyTechProfile(enemy_race=Race.Zerg, one_base_all_in=True),
        supply_used=48,
        frontline_units=8,
        marine_count=8,
        hellion_count=0,
        banshee_count=0,
        medivac_count=0,
        engineering_bays_ready=0,
        missile_turrets_ready=0,
        stim_started=False,
        stim_ready=False,
        attacking_units=0,
    )

    assert decision.posture == CombatPosture.HOLD_WALL
    assert decision.should_attack is False
    assert decision.harass_directive == HarassDirective.RETREAT_HOME


def test_combat_controller_delays_hellion_banshee_move_out_until_muta_safety_ready():
    controller = CombatController()
    profile = EnemyTechProfile(enemy_race=Race.Zerg, pre_spire_suspected=True, tvz_plan=TvZPlan.PRE_SPIRE_SUSPECTED)
    hold = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO,
        opening_build=TerranBuildId.HELLION_BANSHEE,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.ECONOMIC,
        profile=profile,
        supply_used=106,
        frontline_units=20,
        marine_count=18,
        hellion_count=4,
        banshee_count=2,
        medivac_count=2,
        engineering_bays_ready=0,
        missile_turrets_ready=0,
        stim_started=True,
        stim_ready=False,
        attacking_units=0,
    )

    assert hold.posture == CombatPosture.STABILIZE
    assert hold.should_attack is False
    assert hold.harass_directive == HarassDirective.PICK_OFF_DRONES

    release = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO,
        opening_build=TerranBuildId.HELLION_BANSHEE,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.ECONOMIC,
        profile=profile,
        supply_used=112,
        frontline_units=22,
        marine_count=28,
        hellion_count=4,
        banshee_count=2,
        medivac_count=2,
        engineering_bays_ready=1,
        missile_turrets_ready=2,
        stim_started=True,
        stim_ready=False,
        attacking_units=0,
    )

    assert release.posture == CombatPosture.MOVE_OUT
    assert release.should_attack is True


def test_combat_controller_recalls_hellion_banshee_harass_on_muta_confirmation():
    controller = CombatController()
    decision = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO,
        opening_build=TerranBuildId.HELLION_BANSHEE,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.DEFENSIVE,
        profile=EnemyTechProfile(enemy_race=Race.Zerg, fast_air=True, tvz_plan=TvZPlan.SPIRE_MUTA, pre_spire_suspected=True),
        supply_used=108,
        frontline_units=18,
        marine_count=24,
        hellion_count=4,
        banshee_count=2,
        medivac_count=2,
        engineering_bays_ready=1,
        missile_turrets_ready=2,
        stim_started=True,
        stim_ready=False,
        attacking_units=0,
    )

    assert decision.harass_directive == HarassDirective.RETREAT_HOME
    assert decision.muta_safety_ready is True


def test_combat_controller_memory_delay_requires_stim_for_two_one_one_move_out():
    controller = CombatController()
    baseline = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO,
        opening_build=TerranBuildId.TWO_ONE_ONE,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.ECONOMIC,
        profile=EnemyTechProfile(enemy_race=Race.Zerg),
        supply_used=92,
        frontline_units=16,
        marine_count=16,
        hellion_count=0,
        banshee_count=0,
        medivac_count=2,
        engineering_bays_ready=0,
        missile_turrets_ready=0,
        stim_started=False,
        stim_ready=False,
        attacking_units=0,
        now=320,
    )
    delayed = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO,
        opening_build=TerranBuildId.TWO_ONE_ONE,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.ECONOMIC,
        profile=EnemyTechProfile(enemy_race=Race.Zerg),
        supply_used=92,
        frontline_units=16,
        marine_count=16,
        hellion_count=0,
        banshee_count=0,
        medivac_count=2,
        engineering_bays_ready=0,
        missile_turrets_ready=0,
        stim_started=False,
        stim_ready=False,
        attacking_units=0,
        now=320,
        memory_bias=MemoryBias(
            source="opponent",
            combat_bias=CombatBias(delay_move_out=True),
        ),
    )

    assert baseline.posture == CombatPosture.MOVE_OUT
    assert delayed.posture == CombatPosture.STABILIZE


def test_combat_controller_memory_safe_anti_air_blocks_move_out_until_ready():
    controller = CombatController()
    profile = EnemyTechProfile(enemy_race=Race.Zerg, unresolved_tech=True, main_tech_stale=True)
    delayed = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO,
        opening_build=TerranBuildId.HELLION_BANSHEE,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.ECONOMIC,
        profile=profile,
        supply_used=112,
        frontline_units=22,
        marine_count=28,
        hellion_count=4,
        banshee_count=2,
        medivac_count=2,
        engineering_bays_ready=0,
        missile_turrets_ready=0,
        stim_started=True,
        stim_ready=False,
        attacking_units=0,
        now=330,
        memory_bias=MemoryBias(
            source="opponent",
            production_bias=ProductionBias(safe_anti_air=True),
            combat_bias=CombatBias(delay_move_out=True),
        ),
    )
    released = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO,
        opening_build=TerranBuildId.HELLION_BANSHEE,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.ECONOMIC,
        profile=profile,
        supply_used=112,
        frontline_units=22,
        marine_count=28,
        hellion_count=4,
        banshee_count=2,
        medivac_count=2,
        engineering_bays_ready=1,
        missile_turrets_ready=2,
        stim_started=True,
        stim_ready=False,
        attacking_units=0,
        now=330,
        memory_bias=MemoryBias(
            source="opponent",
            production_bias=ProductionBias(safe_anti_air=True),
            combat_bias=CombatBias(delay_move_out=True),
        ),
    )

    assert delayed.posture == CombatPosture.STABILIZE
    assert "tech resolves" in delayed.next_move_out.lower()
    assert released.posture == CombatPosture.MOVE_OUT


def test_combat_controller_memory_prefers_counterpush_after_hold_against_greed():
    controller = CombatController()
    profile = EnemyTechProfile(
        enemy_race=Race.Zerg,
        greedy_third=True,
        enemy_expansions=3,
        evidence=(ThreatEvidence(ThreatEvidenceKind.EARLY_PRESSURE, 120, 240, "Earlier pressure held"),),
    )
    decision = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO,
        opening_build=TerranBuildId.HELLION_BANSHEE,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.ECONOMIC,
        profile=profile,
        supply_used=104,
        frontline_units=18,
        marine_count=22,
        hellion_count=0,
        banshee_count=0,
        medivac_count=2,
        engineering_bays_ready=0,
        missile_turrets_ready=0,
        stim_started=False,
        stim_ready=False,
        attacking_units=0,
        now=340,
        memory_bias=MemoryBias(
            source="opponent",
            production_bias=ProductionBias(greed_punish=True),
            combat_bias=CombatBias(prefer_counterpush=True, drop_aggressive=True),
        ),
    )

    assert decision.posture == CombatPosture.MOVE_OUT
    assert decision.next_move_out == "Counterpush after hold"


def test_combat_controller_live_zerg_threat_overrides_memory_driven_aggression():
    controller = CombatController()
    profile = EnemyTechProfile(enemy_race=Race.Zerg, tvz_plan=TvZPlan.ROACH_BUST, early_pressure=True)
    decision = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO,
        opening_build=TerranBuildId.HELLION_BANSHEE,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.DEFENSIVE,
        profile=profile,
        supply_used=90,
        frontline_units=12,
        marine_count=16,
        hellion_count=2,
        banshee_count=1,
        medivac_count=2,
        engineering_bays_ready=0,
        missile_turrets_ready=0,
        stim_started=False,
        stim_ready=False,
        attacking_units=0,
        now=300,
        memory_bias=MemoryBias(
            source="opponent",
            production_bias=ProductionBias(greed_punish=True),
            combat_bias=CombatBias(prefer_counterpush=True, drop_aggressive=True),
        ),
    )

    assert decision.posture == CombatPosture.STABILIZE
    assert decision.should_attack is False


def test_production_controller_bio_guarantees_starport_and_medivacs():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.TWO_ONE_ONE,
        active_build=TerranBuildId.BIO,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=EnemyTechProfile(enemy_race=Race.Zerg),
        posture=CombatPosture.MOVE_OUT,
        supply_used=96,
    )

    assert demand.starports >= 2
    assert demand.medivac_min >= 6
    assert demand.barracks >= 4


def test_production_controller_safe_ground_memory_keeps_bunker_delays_third_and_raises_marines():
    controller = ProductionController()
    baseline = controller.build_demand(
        opening_build=TerranBuildId.TWO_ONE_ONE,
        active_build=TerranBuildId.BIO,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=EnemyTechProfile(enemy_race=Race.Zerg),
        posture=CombatPosture.STABILIZE,
        supply_used=82,
        now=290,
        townhall_count=2,
    )
    demand = controller.build_demand(
        opening_build=TerranBuildId.TWO_ONE_ONE,
        active_build=TerranBuildId.BIO,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=EnemyTechProfile(enemy_race=Race.Zerg),
        posture=CombatPosture.STABILIZE,
        supply_used=82,
        now=290,
        townhall_count=2,
        memory_bias=MemoryBias(
            source="opponent",
            production_bias=ProductionBias(safe_ground=True),
            combat_bias=CombatBias(delay_move_out=True),
        ),
    )

    assert baseline.take_third is True
    assert demand.bunkers >= 1
    assert demand.take_third is False
    assert demand.marine_target >= 96


def test_production_controller_safe_anti_air_memory_forces_earlier_ebays_and_turrets():
    controller = ProductionController()
    profile = EnemyTechProfile(enemy_race=Race.Zerg, unresolved_tech=True, main_tech_stale=True)
    demand = controller.build_demand(
        opening_build=TerranBuildId.HELLION_BANSHEE,
        active_build=TerranBuildId.BIO,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=profile,
        posture=CombatPosture.STABILIZE,
        supply_used=112,
        now=330,
        townhall_count=3,
        memory_bias=MemoryBias(
            source="opponent",
            production_bias=ProductionBias(safe_anti_air=True),
            combat_bias=CombatBias(delay_move_out=True),
        ),
    )

    assert demand.engineering_bays >= 2
    assert demand.missile_turrets >= 4


def test_production_controller_greed_memory_unlocks_earlier_third():
    controller = ProductionController()
    profile = EnemyTechProfile(enemy_race=Race.Zerg, greedy_third=True, enemy_expansions=3, tvz_plan=TvZPlan.GREEDY_HATCH)
    demand = controller.build_demand(
        opening_build=TerranBuildId.HELLION_BANSHEE,
        active_build=TerranBuildId.HELLION_BANSHEE,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=profile,
        posture=CombatPosture.STABILIZE,
        supply_used=62,
        now=260,
        townhall_count=2,
        memory_bias=MemoryBias(
            source="opponent",
            production_bias=ProductionBias(greed_punish=True),
            combat_bias=CombatBias(prefer_counterpush=True, drop_aggressive=True),
        ),
    )

    assert demand.take_third is True


def test_production_controller_greed_memory_relaxes_static_defense_on_live_economic_state():
    controller = ProductionController()
    profile = EnemyTechProfile(enemy_race=Race.Zerg, greedy_third=True, enemy_expansions=3, tvz_plan=TvZPlan.GREEDY_HATCH)
    baseline = controller.build_demand(
        opening_build=TerranBuildId.HELLION_BANSHEE,
        active_build=TerranBuildId.BIO,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=profile,
        posture=CombatPosture.STABILIZE,
        supply_used=100,
        now=330,
        townhall_count=2,
    )
    demand = controller.build_demand(
        opening_build=TerranBuildId.HELLION_BANSHEE,
        active_build=TerranBuildId.BIO,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=profile,
        posture=CombatPosture.STABILIZE,
        supply_used=100,
        now=330,
        townhall_count=2,
        memory_bias=MemoryBias(
            source="opponent",
            production_bias=ProductionBias(greed_punish=True),
            combat_bias=CombatBias(prefer_counterpush=True, drop_aggressive=True),
        ),
    )

    assert baseline.bunkers >= 1
    assert demand.bunkers == 0


def test_production_controller_bio_adds_anti_air_infrastructure_on_lair_tech():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.HELLION_BANSHEE,
        active_build=TerranBuildId.BIO,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=EnemyTechProfile(enemy_race=Race.Zerg, tvz_plan=TvZPlan.LAIR_TECH),
        posture=CombatPosture.STABILIZE,
        supply_used=78,
    )

    assert demand.engineering_bays >= 1
    assert demand.missile_turrets >= 2
    assert demand.viking_target == 0


def test_production_controller_bio_adds_anti_air_infrastructure_on_pre_spire_suspicion():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.HELLION_BANSHEE,
        active_build=TerranBuildId.BIO,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=EnemyTechProfile(enemy_race=Race.Zerg, pre_spire_suspected=True, tvz_plan=TvZPlan.PRE_SPIRE_SUSPECTED),
        posture=CombatPosture.STABILIZE,
        supply_used=74,
    )

    assert demand.engineering_bays >= 1
    assert demand.missile_turrets >= 2
    assert demand.marine_target >= 96


def test_production_controller_hellion_banshee_hands_off_starport_to_medivacs():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.HELLION_BANSHEE,
        active_build=TerranBuildId.BIO,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=EnemyTechProfile(enemy_race=Race.Zerg, tvz_plan=TvZPlan.UNKNOWN),
        posture=CombatPosture.MOVE_OUT,
        supply_used=98,
    )

    assert demand.starports >= 2
    assert demand.starport_reactors >= 1
    assert demand.medivac_min >= 4


def test_production_controller_tvp_air_opening_switches_to_banshee_raven_safety_branch():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.AIR,
        active_build=TerranBuildId.AIR,
        phase=TerranPhase.OPENING,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, unresolved_tech=True, tvp_plan=TvPPlan.ORACLE_OPENING),
        posture=CombatPosture.STABILIZE,
        supply_used=58,
        townhall_count=2,
    )

    assert demand.banshee_target == 1
    assert demand.raven_target == 1
    assert demand.tank_target >= 0


def test_production_controller_tvp_dark_templar_opening_gets_early_detection_package():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.AIR,
        active_build=TerranBuildId.AIR,
        phase=TerranPhase.OPENING,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.DARK_TEMPLAR),
        posture=CombatPosture.HOLD_WALL,
        supply_used=54,
        now=230,
        townhall_count=2,
    )

    assert demand.raven_target >= 1
    assert demand.engineering_bays >= 1
    assert demand.missile_turrets >= 4
    assert demand.bunkers >= 1
    assert demand.marine_target >= 24


def test_production_controller_tvp_unresolved_opening_forces_shell_before_confirmation():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.AIR,
        active_build=TerranBuildId.AIR,
        phase=TerranPhase.OPENING,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, unresolved_tech=True),
        posture=CombatPosture.STABILIZE,
        supply_used=58,
        now=245,
        townhall_count=2,
    )

    assert demand.engineering_bays >= 1
    assert demand.missile_turrets >= 2
    assert demand.starports >= 2
    assert demand.starport_reactors >= 1
    assert demand.raven_target >= 1
    assert demand.marine_target >= 24
    assert demand.gas_max <= 4


def test_production_controller_tvp_skytoss_opening_starts_second_starport_and_vikings():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.AIR,
        active_build=TerranBuildId.AIR,
        phase=TerranPhase.OPENING,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.SKYTOSS_PIVOT, fast_air=True),
        posture=CombatPosture.STABILIZE,
        supply_used=60,
        now=255,
        townhall_count=2,
    )

    assert demand.banshee_target == 1
    assert demand.raven_target >= 1
    assert demand.starports >= 2
    assert demand.starport_reactors >= 1
    assert demand.viking_target >= 4


def test_production_controller_tvp_confirmed_skytoss_opening_escalates_to_third_starport():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.AIR,
        active_build=TerranBuildId.AIR,
        phase=TerranPhase.OPENING,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.SKYTOSS_PIVOT, fast_air=True),
        posture=CombatPosture.STABILIZE,
        supply_used=72,
        now=305,
        townhall_count=2,
    )

    assert demand.starports >= 3
    assert demand.starport_reactors >= 2
    assert demand.viking_target >= 6
    assert demand.missile_turrets >= 4


def test_production_controller_tvp_dark_templar_bio_holds_medivacs_for_detection_shell():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.AIR,
        active_build=TerranBuildId.BIO_MINES,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.DARK_TEMPLAR, unresolved_tech=True),
        posture=CombatPosture.STABILIZE,
        supply_used=96,
        now=330,
        townhall_count=2,
    )

    assert demand.raven_target >= 2
    assert demand.missile_turrets >= 4
    assert demand.medivac_min == 0


def test_production_controller_tvp_unresolved_bio_keeps_second_starport_and_ravens_online():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.AIR,
        active_build=TerranBuildId.BIO_MINES,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, unresolved_tech=True),
        posture=CombatPosture.STABILIZE,
        supply_used=80,
        now=285,
        townhall_count=2,
    )

    assert demand.starports >= 2
    assert demand.starport_reactors >= 1
    assert demand.raven_target >= 2
    assert demand.tank_target >= 2
    assert demand.marine_target >= 96
    assert demand.medivac_min == 0
    assert demand.gas_max <= 4


def test_production_controller_tvp_skytoss_bio_suppresses_medivacs_for_air_takeover():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.AIR,
        active_build=TerranBuildId.BIO_MINES,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.SKYTOSS_PIVOT, fast_air=True, enemy_expansions=2),
        posture=CombatPosture.STABILIZE,
        supply_used=112,
        now=390,
        townhall_count=2,
    )

    assert demand.starports >= 3
    assert demand.viking_target >= 6
    assert demand.medivac_min == 0
    assert demand.gas_min >= 5


def test_production_controller_bio_mines_adds_second_factory_and_mine_targets():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.AIR,
        active_build=TerranBuildId.BIO_MINES,
        phase=TerranPhase.TRANSITION_WINDOW,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.FAST_THIRD, enemy_expansions=3),
        posture=CombatPosture.STABILIZE,
        supply_used=102,
        townhall_count=3,
    )

    assert demand.factories >= 2
    assert demand.factory_reactors >= 1
    assert demand.widow_mine_target >= 4
    assert demand.defensive_mine_target >= 2
    assert demand.vision_mine_target >= 2


def test_production_controller_tvp_skytoss_scales_real_anti_air_package():
    controller = ProductionController()
    demand = controller.build_demand(
        opening_build=TerranBuildId.AIR,
        active_build=TerranBuildId.BIO_MINES,
        phase=TerranPhase.MIDGAME,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.SKYTOSS_PIVOT, fast_air=True, enemy_expansions=3),
        posture=CombatPosture.STABILIZE,
        supply_used=118,
        now=500,
        townhall_count=3,
    )

    assert demand.starports >= 3
    assert demand.engineering_bays >= 2
    assert demand.missile_turrets >= 6
    assert demand.viking_target >= 6
    assert demand.raven_target >= 2
    assert demand.medivac_min <= 6


def test_combat_controller_tvp_waits_for_detection_before_move_out():
    controller = CombatController()
    decision = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO_MINES,
        opening_build=TerranBuildId.AIR,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.DEFENSIVE,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, unresolved_tech=True, tvp_plan=TvPPlan.DARK_TEMPLAR),
        supply_used=92,
        frontline_units=18,
        marine_count=20,
        hellion_count=0,
        banshee_count=1,
        medivac_count=2,
        tank_count=1,
        raven_count=0,
        engineering_bays_ready=0,
        missile_turrets_ready=0,
        scan_bank_ready=False,
        stim_started=True,
        stim_ready=False,
        attacking_units=0,
        now=305,
    )

    assert decision.posture == CombatPosture.STABILIZE
    assert "detection" in decision.next_move_out.lower()


def test_tvp_detection_ready_for_dark_templar_requires_raven_or_real_shell():
    profile = EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.DARK_TEMPLAR)

    assert not tvp_detection_ready(profile, raven_count=0, engineering_bays_ready=1, missile_turrets_ready=2, scan_bank_ready=False)
    assert not tvp_detection_ready(profile, raven_count=0, engineering_bays_ready=0, missile_turrets_ready=0, scan_bank_ready=True)
    assert tvp_detection_ready(profile, raven_count=1, engineering_bays_ready=0, missile_turrets_ready=0, scan_bank_ready=False)
    assert tvp_detection_ready(profile, raven_count=0, engineering_bays_ready=1, missile_turrets_ready=4, scan_bank_ready=False)
    assert tvp_detection_ready(profile, raven_count=0, engineering_bays_ready=1, missile_turrets_ready=2, scan_bank_ready=True)


def test_combat_controller_tvp_skytoss_waits_for_vikings_and_turret_shell():
    controller = CombatController()
    decision = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO_MINES,
        opening_build=TerranBuildId.AIR,
        phase=TerranPhase.MIDGAME,
        threat_state=ThreatState.ECONOMIC,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.SKYTOSS_PIVOT, fast_air=True),
        supply_used=124,
        frontline_units=26,
        marine_count=30,
        hellion_count=0,
        banshee_count=1,
        medivac_count=4,
        tank_count=2,
        raven_count=1,
        viking_count=4,
        engineering_bays_ready=2,
        missile_turrets_ready=2,
        scan_bank_ready=True,
        stim_started=True,
        stim_ready=True,
        attacking_units=0,
        now=510,
    )

    assert decision.posture == CombatPosture.STABILIZE
    assert "anti-skytoss" in decision.next_move_out.lower()


def test_combat_controller_tvp_dark_templar_waits_for_shell_without_raven():
    controller = CombatController()
    decision = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO_MINES,
        opening_build=TerranBuildId.AIR,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.ECONOMIC,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.DARK_TEMPLAR),
        supply_used=104,
        frontline_units=24,
        marine_count=32,
        hellion_count=0,
        banshee_count=1,
        medivac_count=2,
        tank_count=2,
        raven_count=0,
        engineering_bays_ready=1,
        missile_turrets_ready=2,
        scan_bank_ready=True,
        stim_started=True,
        stim_ready=True,
        attacking_units=0,
        now=360,
    )

    assert decision.posture == CombatPosture.STABILIZE
    assert "dt turret shell" in decision.next_move_out.lower()


def test_combat_controller_tvp_punishes_fast_third_after_safety_clears():
    controller = CombatController()
    decision = controller.evaluate(
        previous_posture=CombatPosture.STABILIZE,
        active_build=TerranBuildId.BIO_MINES,
        opening_build=TerranBuildId.AIR,
        phase=TerranPhase.TRANSITION_WINDOW,
        threat_state=ThreatState.ECONOMIC,
        profile=EnemyTechProfile(enemy_race=Race.Protoss, tvp_plan=TvPPlan.FAST_THIRD, enemy_expansions=3),
        supply_used=100,
        frontline_units=20,
        marine_count=24,
        hellion_count=0,
        banshee_count=1,
        medivac_count=2,
        tank_count=1,
        raven_count=1,
        engineering_bays_ready=1,
        missile_turrets_ready=2,
        scan_bank_ready=True,
        stim_started=True,
        stim_ready=False,
        attacking_units=0,
        now=330,
    )

    assert decision.posture == CombatPosture.MOVE_OUT
    assert "fast protoss third" in decision.next_move_out.lower()


def test_muta_safety_ready_requires_marines_medivacs_ebay_and_turrets():
    profile = EnemyTechProfile(enemy_race=Race.Zerg, pre_spire_suspected=True, tvz_plan=TvZPlan.PRE_SPIRE_SUSPECTED)
    assert muta_safety_ready(profile, marine_count=24, medivac_count=2, engineering_bays_ready=1, missile_turrets_ready=2)
    assert not muta_safety_ready(profile, marine_count=24, medivac_count=1, engineering_bays_ready=1, missile_turrets_ready=2)


def test_drop_controller_only_enables_tvz_bio_after_opening():
    disabled = evaluate_drop(enemy_race=Race.Protoss, profile=EnemyTechProfile(enemy_race=Race.Protoss))
    assert disabled.enabled is False
    assert disabled.directive == DropDirective.NONE

    opening = evaluate_drop(phase=TerranPhase.OPENING)
    assert opening.enabled is False

    mech = evaluate_drop(active_build=TerranBuildId.MECH)
    assert mech.enabled is False


def test_drop_controller_blocks_during_hold_wall_retreat_and_emergency():
    hold = evaluate_drop(combat_posture=CombatPosture.HOLD_WALL)
    assert hold.directive == DropDirective.NONE
    assert "hold_wall" in hold.status

    retreat = evaluate_drop(combat_posture=CombatPosture.RETREAT)
    assert retreat.directive == DropDirective.NONE
    assert "retreat" in retreat.status

    emergency = evaluate_drop(threat_state=ThreatState.EMERGENCY)
    assert emergency.directive == DropDirective.NONE
    assert "emergency" in emergency.status


def test_drop_controller_requires_muta_safety_before_tvz_drop():
    profile = EnemyTechProfile(enemy_race=Race.Zerg, pre_spire_suspected=True, tvz_plan=TvZPlan.PRE_SPIRE_SUSPECTED, enemy_expansions=3)
    mission = evaluate_drop(profile=profile, muta_safety_ready=False)
    assert mission.directive == DropDirective.NONE
    assert "muta safety" in mission.status


def test_drop_controller_safe_anti_air_memory_blocks_unresolved_midgame_drop():
    mission = evaluate_drop(
        profile=EnemyTechProfile(enemy_race=Race.Zerg, unresolved_tech=True, main_tech_stale=True, enemy_expansions=3),
        now=330,
        muta_safety_ready=False,
        memory_bias=MemoryBias(
            source="opponent",
            production_bias=ProductionBias(safe_anti_air=True),
            combat_bias=CombatBias(delay_move_out=True),
        ),
    )
    assert mission.directive == DropDirective.NONE
    assert "anti-air memory" in mission.status


def test_drop_controller_prefers_third_before_main_until_main_tech_is_needed():
    third = evaluate_drop(
        profile=EnemyTechProfile(enemy_race=Race.Zerg, enemy_expansions=3),
        main_staleness=55,
        third_staleness=18,
    )
    assert third.target == DropTargetKind.THIRD_MINERAL
    assert third.directive == DropDirective.START

    main = evaluate_drop(
        profile=EnemyTechProfile(enemy_race=Race.Zerg, enemy_expansions=2, main_tech_stale=True),
        main_staleness=18,
        third_staleness=999,
    )
    assert main.target == DropTargetKind.MAIN_MINERAL
    assert main.directive == DropDirective.START


def test_drop_controller_recalls_active_drop_on_visible_muta_or_home_defense():
    active = DropMission(
        directive=DropDirective.CONTINUE,
        phase=DropPhase.HARASS,
        target=DropTargetKind.THIRD_MINERAL,
        status="Harassing worker line",
        enabled=True,
        cargo_size=8,
    )
    recall = evaluate_drop(
        current_mission=active,
        profile=EnemyTechProfile(enemy_race=Race.Zerg, pre_spire_suspected=True, tvz_plan=TvZPlan.SPIRE_MUTA, enemy_expansions=3),
        muta_safety_ready=False,
    )
    assert recall.directive == DropDirective.RECALL
    assert recall.cooldown_until > 420

    home = evaluate_drop(current_mission=active, home_under_attack=True)
    assert home.directive == DropDirective.RECALL


def test_drop_controller_enforces_cooldown_and_main_army_marine_floor():
    cooling = evaluate_drop(current_mission=DropMission(cooldown_until=450), now=420)
    assert cooling.directive == DropDirective.NONE
    assert "cooldown" in cooling.status

    low_marines = evaluate_drop(total_marines=22, frontline_units=18, free_marines=8)
    assert low_marines.directive == DropDirective.NONE
    assert "bio units" in low_marines.status


def test_drop_controller_allows_move_out_drop_with_real_spare_bio_and_two_medivacs():
    move_out = evaluate_drop(
        combat_posture=CombatPosture.MOVE_OUT,
        ready_medivacs=2,
        total_marines=28,
        frontline_units=26,
        free_marines=10,
    )

    assert move_out.directive == DropDirective.START
    assert move_out.target == DropTargetKind.THIRD_MINERAL


def test_drop_controller_greed_memory_unlocks_earlier_move_out_drop():
    move_out = evaluate_drop(
        combat_posture=CombatPosture.MOVE_OUT,
        ready_medivacs=1,
        total_marines=24,
        frontline_units=22,
        free_marines=8,
        attacking_units=0,
        memory_bias=MemoryBias(
            source="opponent",
            production_bias=ProductionBias(greed_punish=True),
            combat_bias=CombatBias(drop_aggressive=True, prefer_counterpush=True),
        ),
    )

    assert move_out.directive == DropDirective.START
    assert move_out.target == DropTargetKind.THIRD_MINERAL


def test_drop_controller_requires_target_refresh_before_launch():
    stale_third = evaluate_drop(
        profile=EnemyTechProfile(enemy_race=Race.Zerg, enemy_expansions=3),
        third_staleness=75,
        outer_staleness=999,
    )
    assert stale_third.directive == DropDirective.NONE
    assert stale_third.target == DropTargetKind.THIRD_MINERAL
    assert stale_third.refresh_required is True


def test_layout_profile_keeps_wall_slots_out_of_production_rows():
    wall_depots = (Point2((1, 1)), Point2((3, 1)), Point2((5, 1)))
    wall_barracks = Point2((2.5, 3.5))
    buildings3x3 = [
        wall_barracks,
        Point2((10.5, 10.5)),
        Point2((14.5, 10.5)),
        Point2((18.5, 10.5)),
        Point2((22.5, 10.5)),
        Point2((26.5, 10.5)),
        Point2((30.5, 10.5)),
        Point2((34.5, 10.5)),
    ]
    profile = build_layout_profile(
        buildings2x2=wall_depots,
        buildings3x3=buildings3x3,
        wall2x2=wall_depots,
        wall_barracks=wall_barracks,
        bunker_positions=(Point2((8, 8)),),
        turret_positions=(Point2((12, 12)), Point2((20, 20))),
        defensive_mine_positions=(Point2((16, 16)), Point2((24, 24))),
    )

    combined_slots = set(profile.barracks_slots) | set(profile.factory_slots) | set(profile.starport_slots)
    assert wall_barracks not in combined_slots
    assert not any(slot in wall_depots for slot in combined_slots)
    assert profile.reservation_errors == ()


def test_partition_production_slots_keeps_factory_and_starport_space_in_small_layouts():
    slots = tuple(Point2((4 * index + 0.5, 10.5)) for index in range(8))
    barracks_slots, factory_slots, starport_slots = partition_production_slots(slots)

    assert len(barracks_slots) == 4
    assert len(factory_slots) == 2
    assert len(starport_slots) == 2


def test_validate_layout_profile_detects_anchor_conflicts():
    profile = TerranLayoutProfile(
        wall_depots=(Point2((1, 1)),),
        wall_barracks=Point2((2.5, 3.5)),
        barracks_slots=(Point2((10.5, 10.5)),),
        factory_slots=(Point2((14.5, 10.5)),),
        starport_slots=(Point2((18.5, 10.5)),),
        bunker_positions=(Point2((14.5, 10.5)),),
        turret_positions=(Point2((18.5, 10.5)), Point2((30.5, 30.5))),
        defensive_mine_positions=(Point2((14.5, 10.5)), Point2((40.5, 40.5))),
    )

    validated = validate_layout_profile(profile)
    assert "bunker_anchor_conflict" in validated.reservation_errors
    assert "turret_anchor_conflict" in validated.reservation_errors
    assert "mine_anchor_conflict" in validated.reservation_errors


def test_build_label_uses_human_readable_names():
    assert build_label(TerranBuildId.HELLION_BANSHEE) == "Hellion-Banshee"
    assert build_label(TerranBuildId.AIR) == "1-1-1 Banshee"
    assert build_label(TerranBuildId.BIO_MINES) == "Bio Mines"
    assert build_label(TerranBuildId.CC_FIRST) == "CC First"


def test_registry_contains_all_canonical_builds():
    registry = TerranBuildRegistry(None, None)
    assert set(registry.specs.keys()) == {
        TerranBuildId.HELLION_BANSHEE,
        TerranBuildId.TWO_ONE_ONE,
        TerranBuildId.BIO,
        TerranBuildId.BIO_MINES,
        TerranBuildId.MECH,
        TerranBuildId.CC_FIRST,
        TerranBuildId.AIR,
    }
    assert registry.specs[TerranBuildId.HELLION_BANSHEE].transitions == (TerranBuildId.BIO, TerranBuildId.BIO_MINES)
    assert registry.specs[TerranBuildId.AIR].transitions == (TerranBuildId.BIO, TerranBuildId.BIO_MINES, TerranBuildId.MECH)


def test_registry_can_instantiate_primary_and_secondary_playbooks():
    registry = TerranBuildRegistry(None, None)
    assert isinstance(registry.create_master_plan(), BuildOrder)
    assert isinstance(registry.hellion_banshee_opening(), BuildOrder)
    assert isinstance(registry.two_one_one_opening(), BuildOrder)
    assert isinstance(registry.bio_opening(), BuildOrder)
    assert isinstance(registry.bio_mines_macro(), BuildOrder)
    assert isinstance(registry.air_opening(), BuildOrder)
    assert isinstance(registry.mech_opening(), BuildOrder)
    assert isinstance(registry.cc_first_opening(), BuildOrder)
