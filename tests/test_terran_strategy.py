import sub_module

from sc2.data import Race
from sc2.position import Point2
from sharpy.plans import BuildOrder

from terranbot.builds import TerranBuildRegistry
from terranbot.layout import build_layout_profile, partition_production_slots
from terranbot.strategy import (
    EnemyTechProfile,
    TerranBuildId,
    ThreatState,
    TerranPhase,
    TransitionDecision,
    build_label,
    choose_opening,
    choose_transition,
    default_opening_for_race,
    phase_for_time,
    should_commit_attack,
    should_force_attack,
    should_hold_wall,
)


def test_default_opening_by_race():
    assert default_opening_for_race(Race.Zerg) == TerranBuildId.TWO_ONE_ONE
    assert default_opening_for_race(Race.Protoss) == TerranBuildId.AIR
    assert default_opening_for_race(Race.Terran) == TerranBuildId.AIR


def test_choose_opening_prefers_bio_when_pressure_is_detected():
    profile = EnemyTechProfile(enemy_race=Race.Protoss, proxy=True, early_pressure=True)
    assert choose_opening(TerranBuildId.AIR, profile) == TerranBuildId.BIO


def test_choose_opening_prefers_cc_first_against_safe_fast_expand():
    profile = EnemyTechProfile(enemy_race=Race.Terran, fast_expand=True, enemy_expansions=2)
    assert choose_opening(TerranBuildId.AIR, profile) == TerranBuildId.CC_FIRST


def test_choose_transition_switches_to_mech_for_tank_air_or_ling_bane_muta():
    tank_air = EnemyTechProfile(enemy_race=Race.Terran, tank_air_tvt=True)
    ling_bane_muta = EnemyTechProfile(enemy_race=Race.Zerg, ling_bane_muta=True)

    assert choose_transition(TerranBuildId.AIR, tank_air) == TransitionDecision.MECH
    assert choose_transition(TerranBuildId.TWO_ONE_ONE, ling_bane_muta) == TransitionDecision.MECH
    assert choose_transition(TerranBuildId.CC_FIRST, EnemyTechProfile(enemy_race=Race.Protoss)) == TransitionDecision.BIO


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


def test_bio_attack_requires_medivacs_early_but_not_when_large_midgame():
    assert (
        should_commit_attack(
            active_build=TerranBuildId.BIO,
            phase=TerranPhase.OPENING,
            threat_state=ThreatState.ECONOMIC,
            hold_wall=False,
            force_attack=False,
            supply_used=90,
            frontline_units=20,
            medivac_count=1,
        )
        is False
    )
    assert (
        should_commit_attack(
            active_build=TerranBuildId.BIO,
            phase=TerranPhase.MIDGAME,
            threat_state=ThreatState.DEFENSIVE,
            hold_wall=False,
            force_attack=False,
            supply_used=145,
            frontline_units=30,
            medivac_count=0,
        )
        is True
    )


def test_mech_attack_starts_with_midgame_power_without_being_maxed():
    assert (
        should_commit_attack(
            active_build=TerranBuildId.MECH,
            phase=TerranPhase.MIDGAME,
            threat_state=ThreatState.ECONOMIC,
            hold_wall=False,
            force_attack=False,
            supply_used=125,
            frontline_units=9,
        )
        is True
    )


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
    )

    combined_slots = set(profile.barracks_slots) | set(profile.factory_slots) | set(profile.starport_slots)
    assert wall_barracks not in combined_slots
    assert not any(slot in wall_depots for slot in combined_slots)
    assert profile.bunker_positions == (Point2((8, 8)),)
    assert profile.turret_positions == (Point2((12, 12)), Point2((20, 20)))


def test_partition_production_slots_keeps_factory_and_starport_space_in_small_layouts():
    slots = tuple(Point2((4 * index + 0.5, 10.5)) for index in range(8))
    barracks_slots, factory_slots, starport_slots = partition_production_slots(slots)

    assert len(barracks_slots) == 4
    assert len(factory_slots) == 2
    assert len(starport_slots) == 2


def test_build_label_uses_human_readable_names():
    assert build_label(TerranBuildId.AIR) == "1-1-1 Banshee"
    assert build_label(TerranBuildId.CC_FIRST) == "CC First"


def test_registry_contains_all_canonical_builds():
    registry = TerranBuildRegistry(None, None)
    assert set(registry.specs.keys()) == {
        TerranBuildId.TWO_ONE_ONE,
        TerranBuildId.BIO,
        TerranBuildId.MECH,
        TerranBuildId.CC_FIRST,
        TerranBuildId.AIR,
    }
    assert registry.specs[TerranBuildId.AIR].transitions == (TerranBuildId.BIO, TerranBuildId.MECH)


def test_registry_can_instantiate_master_plan_and_playbooks():
    registry = TerranBuildRegistry(None, None)
    assert isinstance(registry.create_master_plan(), BuildOrder)
    assert isinstance(registry.two_one_one_opening(), BuildOrder)
    assert isinstance(registry.bio_opening(), BuildOrder)
    assert isinstance(registry.mech_opening(), BuildOrder)
    assert isinstance(registry.cc_first_opening(), BuildOrder)
    assert isinstance(registry.air_opening(), BuildOrder)
