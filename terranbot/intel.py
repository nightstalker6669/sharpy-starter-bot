from __future__ import annotations

from typing import Optional, Set

from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId
from sc2.ids.upgrade_id import UpgradeId
from sc2.position import Point2
from sharpy.managers import ManagerBase
from sharpy.managers.core import ZoneManager
from sharpy.managers.extensions import BuildDetector
from sharpy.managers.extensions.build_detector import EnemyMacroBuild, EnemyRushBuild

from terranbot.memory import MemoryBias, TerranMemoryManager
from terranbot.strategy import (
    AdaptiveResponseState,
    CombatDecision,
    CombatController,
    CombatPosture,
    DropController,
    DropMission,
    EnemyTechProfile,
    HarassDirective,
    IntelController,
    ProductionController,
    ProductionDemand,
    ScoutDirective,
    TerranBuildId,
    TerranPhase,
    ThreatEvidenceKind,
    ThreatState,
    TransitionDecision,
    TvZPlan,
    build_label,
    choose_opening,
    choose_transition,
    default_opening_for_race,
    drop_target_label,
    muta_safety_ready,
    phase_for_time,
    threat_state_for_profile,
)

TERRAN_TOWNHALLS: Set[UnitTypeId] = {
    UnitTypeId.COMMANDCENTER,
    UnitTypeId.ORBITALCOMMAND,
    UnitTypeId.PLANETARYFORTRESS,
}
PROTOSS_TOWNHALLS: Set[UnitTypeId] = {UnitTypeId.NEXUS}
ZERG_TOWNHALLS: Set[UnitTypeId] = {UnitTypeId.HATCHERY, UnitTypeId.LAIR, UnitTypeId.HIVE}
GAS_STRUCTURES: Set[UnitTypeId] = {UnitTypeId.REFINERY, UnitTypeId.ASSIMILATOR, UnitTypeId.EXTRACTOR}


class AdaptiveTerranIntelManager(ManagerBase):
    build_detector: BuildDetector
    zone_manager: ZoneManager

    def __init__(self):
        super().__init__()
        self.enemy_profile: EnemyTechProfile = EnemyTechProfile()
        self.response_state: Optional[AdaptiveResponseState] = None
        self.opening_build: Optional[TerranBuildId] = None
        self.active_build: Optional[TerranBuildId] = None
        self.transition_decision = TransitionDecision.NONE
        self.opening_locked = False
        self.transition_locked = False
        self.last_status = ""
        self.intel_controller = IntelController()
        self.production_controller = ProductionController()
        self.combat_controller = CombatController()
        self.drop_controller = DropController()
        self.seen_enemy_types: Set[UnitTypeId] = set()
        self.max_seen_enemy_gases = 0
        self.max_seen_enemy_expansions = 1
        self.max_seen_queen_count = 0
        self.drop_mission = DropMission()
        self.memory_manager: Optional[TerranMemoryManager] = None
        self.last_memory_opening_log = ""
        self.last_memory_scout_log = ""
        self.last_memory_production_log = ""
        self.last_memory_combat_log = ""
        self.last_memory_drop_log = ""

    async def start(self, knowledge: "Knowledge"):
        await super().start(knowledge)
        self.build_detector = knowledge.get_required_manager(BuildDetector)
        self.zone_manager = knowledge.get_required_manager(ZoneManager)
        self.memory_manager = knowledge.get_required_manager(TerranMemoryManager)
        default_build = default_opening_for_race(self.ai.enemy_race)
        self.opening_build = default_build
        self.active_build = default_build
        self.response_state = AdaptiveResponseState(
            opening_build=default_build,
            active_build=default_build,
            phase=TerranPhase.OPENING,
            threat_state=ThreatState.ECONOMIC,
        )

    async def update(self):
        self._update_enemy_memory()
        self.enemy_profile = self._build_enemy_profile()
        phase = phase_for_time(self.ai.time)
        default_build = default_opening_for_race(self.ai.enemy_race)
        memory_bias = self.memory_manager.bias if self.memory_manager is not None else MemoryBias()

        if not self.opening_locked:
            if not self._opening_committed():
                baseline_opening = choose_opening(default_build, self.enemy_profile)
                biased_opening = choose_opening(default_build, self.enemy_profile, memory_bias)
                self._log_memory_opening(baseline_opening, biased_opening, memory_bias)
                self.opening_build = biased_opening
                self.active_build = self.opening_build
            if self._should_lock_opening():
                self.opening_locked = True
        elif self.opening_build is None:
            self.opening_build = default_build
            self.active_build = default_build

        if self.opening_build in {TerranBuildId.BIO, TerranBuildId.MECH}:
            self.transition_decision = (
                TransitionDecision.BIO if self.opening_build == TerranBuildId.BIO else TransitionDecision.MECH
            )
            self.transition_locked = True
            self.active_build = self.opening_build
        elif phase == TerranPhase.TRANSITION_WINDOW and not self.transition_locked:
            self.transition_decision = choose_transition(self.opening_build, self.enemy_profile)
            self.active_build = (
                TerranBuildId.MECH if self.transition_decision == TransitionDecision.MECH else TerranBuildId.BIO
            )
            self.transition_locked = True
        elif self.transition_locked and self.transition_decision == TransitionDecision.BIO:
            self.active_build = TerranBuildId.BIO

        threat_state = threat_state_for_profile(self.enemy_profile)
        cancel_greed = threat_state != ThreatState.ECONOMIC

        baseline_scout = self.intel_controller.scout_directive(
            enemy_race=self.ai.enemy_race,
            phase=phase,
            now=self.ai.time,
            supply_used=self.ai.supply_used,
            main_staleness=self._zone_staleness(0),
            natural_staleness=self._zone_staleness(1),
            third_staleness=self._zone_staleness(2),
            hidden_staleness=self._hidden_base_staleness(),
        )
        scout_directive = self.intel_controller.scout_directive(
            enemy_race=self.ai.enemy_race,
            phase=phase,
            now=self.ai.time,
            supply_used=self.ai.supply_used,
            main_staleness=self._zone_staleness(0),
            natural_staleness=self._zone_staleness(1),
            third_staleness=self._zone_staleness(2),
            hidden_staleness=self._hidden_base_staleness(),
            scout_bias=memory_bias.scout_bias,
        )
        self._log_memory_scout(baseline_scout, scout_directive, memory_bias)

        marines = self.cache.own(UnitTypeId.MARINE).amount
        bio_frontline = self.cache.own({UnitTypeId.MARINE, UnitTypeId.MARAUDER}).amount
        mech_frontline = self.cache.own(
            {UnitTypeId.HELLION, UnitTypeId.CYCLONE, UnitTypeId.SIEGETANK, UnitTypeId.SIEGETANKSIEGED}
        ).amount
        hellions = self.cache.own(UnitTypeId.HELLION).amount
        banshees = self.cache.own(UnitTypeId.BANSHEE).amount
        medivacs = self.cache.own(UnitTypeId.MEDIVAC).amount
        ready_medivacs = self.cache.own(UnitTypeId.MEDIVAC).ready.amount
        engineering_bays = self.cache.own(UnitTypeId.ENGINEERINGBAY).ready.amount
        missile_turrets = self.cache.own(UnitTypeId.MISSILETURRET).ready.amount
        free_marines = self.roles.free_units.of_type({UnitTypeId.MARINE}).amount
        main_staleness = self._zone_staleness(0)
        third_staleness = self._zone_staleness(2)
        outer_staleness = self._outer_drop_staleness()
        home_under_attack = any(zone.is_ours and zone.is_under_attack for zone in self.zone_manager.our_zones)
        baseline_combat = self.combat_controller.evaluate(
            previous_posture=self.response_state.combat_posture if self.response_state else CombatPosture.STABILIZE,
            active_build=self.active_build,
            opening_build=self.opening_build,
            phase=phase,
            threat_state=threat_state,
            profile=self.enemy_profile,
            supply_used=self.ai.supply_used,
            frontline_units=bio_frontline if self.active_build == TerranBuildId.BIO else mech_frontline,
            marine_count=marines,
            hellion_count=hellions,
            banshee_count=banshees,
            medivac_count=medivacs,
            engineering_bays_ready=engineering_bays,
            missile_turrets_ready=missile_turrets,
            stim_started=self.ai.already_pending_upgrade(UpgradeId.STIMPACK) > 0,
            stim_ready=UpgradeId.STIMPACK in self.ai.state.upgrades,
            attacking_units=self.roles.attacking_units.amount,
            now=self.ai.time,
        )
        combat = self.combat_controller.evaluate(
            previous_posture=self.response_state.combat_posture if self.response_state else CombatPosture.STABILIZE,
            active_build=self.active_build,
            opening_build=self.opening_build,
            phase=phase,
            threat_state=threat_state,
            profile=self.enemy_profile,
            supply_used=self.ai.supply_used,
            frontline_units=bio_frontline if self.active_build == TerranBuildId.BIO else mech_frontline,
            marine_count=marines,
            hellion_count=hellions,
            banshee_count=banshees,
            medivac_count=medivacs,
            engineering_bays_ready=engineering_bays,
            missile_turrets_ready=missile_turrets,
            stim_started=self.ai.already_pending_upgrade(UpgradeId.STIMPACK) > 0,
            stim_ready=UpgradeId.STIMPACK in self.ai.state.upgrades,
            attacking_units=self.roles.attacking_units.amount,
            now=self.ai.time,
            memory_bias=memory_bias,
        )
        self._log_memory_combat(baseline_combat, combat, memory_bias)

        baseline_production_demand = self.production_controller.build_demand(
            opening_build=self.opening_build,
            active_build=self.active_build,
            phase=phase,
            profile=self.enemy_profile,
            posture=baseline_combat.posture,
            supply_used=self.ai.supply_used,
            now=self.ai.time,
            townhall_count=self.ai.townhalls.amount,
        )
        production_demand = self.production_controller.build_demand(
            opening_build=self.opening_build,
            active_build=self.active_build,
            phase=phase,
            profile=self.enemy_profile,
            posture=combat.posture,
            supply_used=self.ai.supply_used,
            now=self.ai.time,
            townhall_count=self.ai.townhalls.amount,
            memory_bias=memory_bias,
        )
        self._log_memory_production(baseline_production_demand, production_demand, memory_bias)

        need_detection = self.enemy_profile.cloak_tech or self.enemy_profile.unresolved_tech
        need_anti_air = (
            self.enemy_profile.fast_air
            or self.enemy_profile.cloak_tech
            or self.enemy_profile.tank_air_tvt
            or self.enemy_profile.ling_bane_muta
            or self.enemy_profile.pre_spire_suspected
            or self.enemy_profile.tvz_plan in {TvZPlan.LAIR_TECH, TvZPlan.PRE_SPIRE_SUSPECTED}
        )
        hold_wall = combat.posture == CombatPosture.HOLD_WALL
        take_fast_third = production_demand.take_third and not cancel_greed and not hold_wall
        anti_air_package_ready = (
            marines >= 20
            and medivacs >= 2
            and engineering_bays >= 1
            and missile_turrets >= 2
        )
        safety_ready = muta_safety_ready(
            self.enemy_profile,
            marine_count=marines,
            medivac_count=medivacs,
            engineering_bays_ready=engineering_bays,
            missile_turrets_ready=missile_turrets,
        )
        combined_muta_safety = safety_ready and combat.muta_safety_ready
        if (
            memory_bias.source != "none"
            and memory_bias.production_bias.safe_anti_air
            and self.ai.enemy_race == Race.Zerg
            and self.ai.time >= 5 * 60
            and (self.enemy_profile.main_tech_stale or self.enemy_profile.unresolved_tech)
        ):
            combined_muta_safety = anti_air_package_ready
        baseline_drop_mission = self.drop_controller.evaluate(
            current_mission=self.drop_mission,
            enemy_race=self.ai.enemy_race,
            active_build=self.active_build,
            phase=phase,
            threat_state=threat_state,
            combat_posture=baseline_combat.posture,
            profile=self.enemy_profile,
            now=self.ai.time,
            total_marines=marines,
            frontline_units=bio_frontline if self.active_build == TerranBuildId.BIO else mech_frontline,
            free_marines=free_marines,
            ready_medivacs=ready_medivacs,
            home_under_attack=home_under_attack,
            muta_safety_ready=combined_muta_safety,
            main_staleness=main_staleness,
            third_staleness=third_staleness,
            outer_staleness=outer_staleness,
            attacking_units=self.roles.attacking_units.amount,
        )
        drop_mission = self.drop_controller.evaluate(
            current_mission=self.drop_mission,
            enemy_race=self.ai.enemy_race,
            active_build=self.active_build,
            phase=phase,
            threat_state=threat_state,
            combat_posture=combat.posture,
            profile=self.enemy_profile,
            now=self.ai.time,
            total_marines=marines,
            frontline_units=bio_frontline if self.active_build == TerranBuildId.BIO else mech_frontline,
            free_marines=free_marines,
            ready_medivacs=ready_medivacs,
            home_under_attack=home_under_attack,
            muta_safety_ready=combined_muta_safety,
            main_staleness=main_staleness,
            third_staleness=third_staleness,
            outer_staleness=outer_staleness,
            attacking_units=self.roles.attacking_units.amount,
            memory_bias=memory_bias,
        )
        self._log_memory_drop(baseline_drop_mission, drop_mission, memory_bias)
        self.drop_mission = drop_mission
        need_midgame_scout = phase != TerranPhase.OPENING and (
            scout_directive != ScoutDirective.NONE or drop_mission.refresh_required
        )

        self.response_state = AdaptiveResponseState(
            opening_build=self.opening_build,
            active_build=self.active_build,
            phase=phase,
            threat_state=threat_state,
            transition_decision=self.transition_decision,
            cancel_greed=cancel_greed,
            hold_wall=hold_wall,
            need_detection=need_detection,
            need_anti_air=need_anti_air,
            take_fast_third=take_fast_third,
            transition_to_bio=self.transition_locked and self.active_build == TerranBuildId.BIO,
            transition_to_mech=self.transition_locked and self.active_build == TerranBuildId.MECH,
            force_attack=combat.force_attack,
            need_midgame_scout=need_midgame_scout,
            bank_scans=need_detection
            or scout_directive in {ScoutDirective.TECH_PATH_CHECK, ScoutDirective.HIDDEN_BASE_CHECK}
            or self.enemy_profile.pre_spire_suspected
            or drop_mission.refresh_required
            or (
                memory_bias.scout_bias.scan_bank_early
                and phase != TerranPhase.OPENING
                and main_staleness > 20
            ),
            combat_posture=combat.posture,
            scout_directive=scout_directive,
            harass_directive=combat.harass_directive,
            last_confirmed_scout=self.intel_controller.last_confirmed_scout(
                self.ai.time, self.ai.enemy_race, self.enemy_profile.enemy_expansions
            ),
            next_move_out=combat.next_move_out,
            harass_status=combat.harass_status,
            muta_safety_ready=combined_muta_safety,
            drop_enabled=drop_mission.enabled,
            drop_phase=drop_mission.phase,
            drop_target=drop_mission.target,
            drop_status=drop_mission.status,
            drop_cooldown_until=drop_mission.cooldown_until,
            drop_cargo_size=drop_mission.cargo_size,
            memory_source=memory_bias.source,
            memory_confidence=memory_bias.confidence,
            opening_bias=memory_bias.opening_label,
            scout_bias=memory_bias.scout_bias.label(),
            memory_production_bias=memory_bias.production_label,
            memory_combat_bias=memory_bias.combat_label,
            production_demand=production_demand,
        )
        build_summary = f"{build_label(self.active_build)} [{build_label(self.opening_build)}]"
        self.knowledge.data_manager.set_build(build_summary)

    async def post_update(self):
        if self.response_state is None:
            return
        status = (
            f"Build {build_label(self.active_build)} | Opener {build_label(self.opening_build)} | "
            f"Posture {self.response_state.combat_posture.value}\n"
            f"Scout {self.response_state.last_confirmed_scout} | Next {self.response_state.next_move_out}\n"
            f"Directive {self.response_state.scout_directive.value} | Harass {self.response_state.harass_directive.value}\n"
            f"Memory {self.response_state.memory_source} {self.response_state.memory_confidence:.2f} | "
            f"OpenBias {self.response_state.opening_bias} | ScoutBias {self.response_state.scout_bias} | "
            f"MemProd {self.response_state.memory_production_bias} | MemCombat {self.response_state.memory_combat_bias}\n"
            f"Drop {self.response_state.drop_phase.value} {drop_target_label(self.response_state.drop_target)} "
            f"Cargo {self.response_state.drop_cargo_size} | {self.response_state.drop_status}\n"
            f"AA {self.response_state.need_anti_air} | MutaSafe {self.response_state.muta_safety_ready} | "
            f"{self.response_state.harass_status}"
        )
        if status != self.last_status:
            self.last_status = status
        self.client.debug_text_2d(status, Point2((0.4, 0.19)), None, 12)

    @property
    def state(self) -> AdaptiveResponseState:
        return self.response_state

    def _enemy_townhalls(self) -> int:
        if self.ai.enemy_race == Race.Zerg:
            return self.cache.enemy(ZERG_TOWNHALLS).amount
        if self.ai.enemy_race == Race.Protoss:
            return self.cache.enemy(PROTOSS_TOWNHALLS).amount
        return self.cache.enemy(TERRAN_TOWNHALLS).amount

    def _visible_enemy_gases(self) -> int:
        return self.cache.enemy(GAS_STRUCTURES).amount

    def _zone_staleness(self, index: int) -> float:
        if self.zone_manager is None or index >= len(self.zone_manager.enemy_expansion_zones):
            return 999.0
        zone = self.zone_manager.enemy_expansion_zones[index]
        last_seen = max(zone.last_scouted_center, zone.last_scouted_mineral_line)
        return self.ai.time - last_seen

    def _hidden_base_staleness(self) -> float:
        if self.zone_manager is None or len(self.zone_manager.enemy_expansion_zones) <= 3:
            return 0.0

        staleness = 0.0
        for zone in self.zone_manager.enemy_expansion_zones[3:]:
            last_seen = max(zone.last_scouted_center, zone.last_scouted_mineral_line)
            staleness = max(staleness, self.ai.time - last_seen)
        return staleness

    def _outer_drop_staleness(self) -> float:
        if self.zone_manager is None or len(self.zone_manager.enemy_expansion_zones) <= 3:
            return 999.0

        best = 999.0
        for zone in self.zone_manager.enemy_expansion_zones[3:]:
            if not zone.is_enemys:
                continue
            last_seen = max(zone.last_scouted_center, zone.last_scouted_mineral_line)
            best = min(best, self.ai.time - last_seen)
        return best

    def get_drop_mission(self) -> DropMission:
        return self.drop_mission

    def set_drop_mission(self, mission: DropMission):
        self.drop_mission = mission

    def _log_memory_opening(self, baseline: TerranBuildId, actual: TerranBuildId, memory_bias: MemoryBias):
        if memory_bias.source == "none" or actual == baseline:
            return
        message = (
            f"Memory opener override: {build_label(actual)} over {build_label(baseline)} "
            f"from {memory_bias.source} memory ({memory_bias.opening_reason})"
        )
        if message == self.last_memory_opening_log:
            return
        self.last_memory_opening_log = message
        self.print(message, stats=False)

    def _log_memory_scout(self, baseline: ScoutDirective, actual: ScoutDirective, memory_bias: MemoryBias):
        if memory_bias.source == "none" or actual == baseline:
            return
        message = (
            f"Memory scout bias: {actual.value} over {baseline.value} "
            f"from {memory_bias.source} memory ({memory_bias.scout_bias.reason})"
        )
        if message == self.last_memory_scout_log:
            return
        self.last_memory_scout_log = message
        self.print(message, stats=False)

    def _log_memory_production(
        self,
        baseline: ProductionDemand,
        actual: ProductionDemand,
        memory_bias: MemoryBias,
    ):
        if memory_bias.source == "none":
            return
        changes = []
        if actual.bunkers != baseline.bunkers:
            changes.append(f"bunkers {baseline.bunkers}->{actual.bunkers}")
        if actual.engineering_bays != baseline.engineering_bays:
            changes.append(f"ebays {baseline.engineering_bays}->{actual.engineering_bays}")
        if actual.missile_turrets != baseline.missile_turrets:
            changes.append(f"turrets {baseline.missile_turrets}->{actual.missile_turrets}")
        if actual.marine_target != baseline.marine_target:
            changes.append(f"marines {baseline.marine_target}->{actual.marine_target}")
        if actual.take_third != baseline.take_third:
            changes.append("third=on" if actual.take_third else "third=delayed")
        if not changes:
            return
        message = (
            f"Memory production bias: {', '.join(changes)} "
            f"from {memory_bias.source} memory ({memory_bias.production_bias.reason})"
        )
        if message == self.last_memory_production_log:
            return
        self.last_memory_production_log = message
        self.print(message, stats=False)

    def _log_memory_combat(
        self,
        baseline: CombatDecision,
        actual: CombatDecision,
        memory_bias: MemoryBias,
    ):
        if memory_bias.source == "none":
            return
        if (
            actual.posture == baseline.posture
            and actual.should_attack == baseline.should_attack
            and actual.next_move_out == baseline.next_move_out
        ):
            return
        message = (
            f"Memory combat bias: {actual.posture.value}/{actual.next_move_out} over "
            f"{baseline.posture.value}/{baseline.next_move_out} "
            f"from {memory_bias.source} memory ({memory_bias.combat_bias.reason})"
        )
        if message == self.last_memory_combat_log:
            return
        self.last_memory_combat_log = message
        self.print(message, stats=False)

    def _log_memory_drop(
        self,
        baseline: DropMission,
        actual: DropMission,
        memory_bias: MemoryBias,
    ):
        if memory_bias.source == "none":
            return
        if (
            actual.directive == baseline.directive
            and actual.phase == baseline.phase
            and actual.target == baseline.target
            and actual.status == baseline.status
        ):
            return
        message = (
            f"Memory drop bias: {actual.status} over {baseline.status} "
            f"from {memory_bias.source} memory ({memory_bias.combat_bias.reason})"
        )
        if message == self.last_memory_drop_log:
            return
        self.last_memory_drop_log = message
        self.print(message, stats=False)

    def _update_enemy_memory(self):
        visible_enemy = list(self.ai.enemy_units) + list(self.ai.enemy_structures)
        for enemy in visible_enemy:
            self.seen_enemy_types.add(enemy.type_id)

        self.max_seen_enemy_gases = max(self.max_seen_enemy_gases, self._visible_enemy_gases())
        self.max_seen_enemy_expansions = max(self.max_seen_enemy_expansions, self._enemy_townhalls())
        self.max_seen_queen_count = max(self.max_seen_queen_count, self.cache.enemy({UnitTypeId.QUEEN}).amount)

    def _opening_committed(self) -> bool:
        if self.opening_build == TerranBuildId.HELLION_BANSHEE and self.ai.enemy_race == Race.Zerg:
            return (
                self.cache.own(UnitTypeId.FACTORY).exists
                or self.ai.already_pending(UnitTypeId.FACTORY) > 0
                or self.cache.own(UnitTypeId.STARPORT).exists
                or self.ai.already_pending(UnitTypeId.STARPORT) > 0
            )

        return (
            self.cache.own(UnitTypeId.BARRACKS).exists
            or self.ai.already_pending(UnitTypeId.BARRACKS) > 0
            or self.cache.own(UnitTypeId.FACTORY).exists
            or self.ai.already_pending(UnitTypeId.FACTORY) > 0
            or self.cache.own(UnitTypeId.STARPORT).exists
            or self.ai.already_pending(UnitTypeId.STARPORT) > 0
            or self.ai.townhalls.amount >= 2
            or self.ai.already_pending(UnitTypeId.COMMANDCENTER) > 0
        )

    def _should_lock_opening(self) -> bool:
        if self.opening_build == TerranBuildId.HELLION_BANSHEE and self.ai.enemy_race == Race.Zerg:
            return self._opening_committed() or self.ai.time > 185 or self.opening_build != default_opening_for_race(Race.Zerg)
        return self._opening_committed() or self.ai.time > 110 or self.enemy_profile.fast_expand or self.enemy_profile.early_pressure

    def _build_enemy_profile(self) -> EnemyTechProfile:
        expansions = max(1, self._enemy_townhalls(), self.max_seen_enemy_expansions)
        gases = max(self._visible_enemy_gases(), self.max_seen_enemy_gases)
        rush_build = self.build_detector.rush_build
        macro_build = self.build_detector.macro_build
        enemy_race = self.ai.enemy_race
        now = self.ai.time

        self.intel_controller.expire(now)

        worker_rush = rush_build == EnemyRushBuild.WorkerRush and now < 4 * 60
        proxy = rush_build in {
            EnemyRushBuild.ProxyRax,
            EnemyRushBuild.ProxyZealots,
            EnemyRushBuild.ProxyRobo,
            EnemyRushBuild.CannonRush,
        } and now < 5 * 60

        if worker_rush:
            self.intel_controller.observe(ThreatEvidenceKind.WORKER_RUSH, now, 60, "Worker rush confirmed")
        if proxy:
            self.intel_controller.observe(ThreatEvidenceKind.PROXY, now, 90, "Proxy pressure confirmed")

        zergling_count = self.cache.enemy({UnitTypeId.ZERGLING}).amount
        baneling_count = self.cache.enemy({UnitTypeId.BANELING}).amount
        roach_count = self.cache.enemy({UnitTypeId.ROACH}).amount
        queen_count = max(self.cache.enemy({UnitTypeId.QUEEN}).amount, self.max_seen_queen_count)
        muta_count = self.cache.enemy({UnitTypeId.MUTALISK}).amount
        main_staleness = self._zone_staleness(0)
        lair_seen = bool(self.seen_enemy_types.intersection({UnitTypeId.LAIR, UnitTypeId.HIVE, UnitTypeId.OVERSEER}))
        spire_seen = bool(self.seen_enemy_types.intersection({UnitTypeId.SPIRE, UnitTypeId.MUTALISK}))

        if enemy_race == Race.Zerg and now < 3 * 60 and rush_build in {
            EnemyRushBuild.Pool12,
            EnemyRushBuild.PoolFirst,
            EnemyRushBuild.HatchPool15_14,
        }:
            self.intel_controller.observe(ThreatEvidenceKind.POOL_FIRST, now, 120, "Pool-first pressure")

        if enemy_race == Race.Zerg and expansions <= 2 and now < 5 * 60 and (zergling_count + baneling_count) >= 16:
            self.intel_controller.observe(ThreatEvidenceKind.LING_FLOOD, now, 75, "Ling flood confirmed")

        if enemy_race == Race.Zerg and expansions <= 2 and now < 5.5 * 60 and (
            roach_count >= 4
            or rush_build == EnemyRushBuild.RoachRush
            or (self.cache.enemy({UnitTypeId.ROACHWARREN}).exists and roach_count >= 1)
        ):
            self.intel_controller.observe(ThreatEvidenceKind.ROACH_BUST, now, 75, "Roach bust confirmed")

        if enemy_race == Race.Zerg and expansions >= 3 and now < 5 * 60:
            self.intel_controller.observe(ThreatEvidenceKind.GREEDY_HATCH, now, 120, "Greedy hatch confirmed")

        if enemy_race == Race.Zerg and (
            self.cache.enemy({UnitTypeId.LAIR, UnitTypeId.HIVE, UnitTypeId.OVERSEER}).exists or lair_seen
        ):
            self.intel_controller.observe(ThreatEvidenceKind.LAIR_TECH, now, 180, "Lair tech confirmed")

        pre_spire_suspected = False
        if enemy_race == Race.Zerg:
            lair_visible = self.cache.enemy({UnitTypeId.LAIR, UnitTypeId.HIVE, UnitTypeId.OVERSEER}).exists or lair_seen
            stale_main_tech = now >= 5 * 60 and main_staleness > 35
            gas_heavy = gases >= 4 or (now >= 4.5 * 60 and gases >= 3)
            queen_heavy = queen_count >= 4 or (now >= 4.5 * 60 and queen_count >= 3 and gases >= 4)
            low_roach_commitment = roach_count <= 4 and not self.intel_controller.has(ThreatEvidenceKind.ROACH_BUST, now)
            macro_spire_shape = now >= 5 * 60 and expansions >= 3 and gases >= 4 and queen_heavy and roach_count <= 4
            pre_spire_suspected = (
                not self.cache.enemy({UnitTypeId.SPIRE, UnitTypeId.MUTALISK}).exists
                and not spire_seen
                and not self.intel_controller.has(ThreatEvidenceKind.ROACH_BUST, now)
                and not self.intel_controller.has(ThreatEvidenceKind.LING_FLOOD, now)
                and (
                    (lair_visible and gas_heavy and queen_heavy and low_roach_commitment)
                    or (lair_visible and stale_main_tech and gas_heavy)
                    or macro_spire_shape
                )
            )
            if pre_spire_suspected:
                self.intel_controller.observe(
                    ThreatEvidenceKind.PRE_SPIRE_SUSPECTED,
                    now,
                    75,
                    "Pre-spire suspicion",
                )

        if enemy_race == Race.Zerg and (
            self.cache.enemy({UnitTypeId.SPIRE}).exists
            or muta_count > 0
            or spire_seen
            or macro_build == EnemyMacroBuild.Mutalisks
        ):
            self.intel_controller.observe(ThreatEvidenceKind.SPIRE_MUTA, now, 180, "Spire or muta confirmed")

        fast_air = macro_build in {
            EnemyMacroBuild.BattleCruisers,
            EnemyMacroBuild.Banshees,
            EnemyMacroBuild.Tempests,
            EnemyMacroBuild.Carriers,
            EnemyMacroBuild.Mutalisks,
        } or spire_seen or self.cache.enemy(
            {
                UnitTypeId.STARPORT,
                UnitTypeId.STARGATE,
                UnitTypeId.SPIRE,
                UnitTypeId.FUSIONCORE,
                UnitTypeId.BATTLECRUISER,
                UnitTypeId.BANSHEE,
                UnitTypeId.VOIDRAY,
                UnitTypeId.MUTALISK,
            }
        ).exists
        if fast_air:
            self.intel_controller.observe(ThreatEvidenceKind.FAST_AIR, now, 180, "Fast air confirmed")

        cloak_tech = macro_build in {EnemyMacroBuild.Banshees, EnemyMacroBuild.DarkTemplars} or self.cache.enemy(
            {UnitTypeId.DARKSHRINE, UnitTypeId.BANSHEE, UnitTypeId.GHOSTACADEMY}
        ).exists
        if cloak_tech:
            self.intel_controller.observe(ThreatEvidenceKind.CLOAK, now, 180, "Cloak tech confirmed")

        if enemy_race == Race.Terran and self.cache.enemy(
            {
                UnitTypeId.SIEGETANK,
                UnitTypeId.SIEGETANKSIEGED,
                UnitTypeId.VIKINGFIGHTER,
                UnitTypeId.BANSHEE,
                UnitTypeId.RAVEN,
                UnitTypeId.BATTLECRUISER,
            }
        ).amount >= 3:
            self.intel_controller.observe(ThreatEvidenceKind.TANK_AIR_TVT, now, 180, "Tank air TvT confirmed")

        if enemy_race in {Race.Protoss, Race.Terran} and now > 150 and now < 6 * 60 and expansions <= 2 and gases >= 2 and not fast_air and not cloak_tech:
            self.intel_controller.observe(ThreatEvidenceKind.UNRESOLVED_TECH, now, 45, "Tech unresolved")
        if (
            enemy_race == Race.Zerg
            and now >= 5 * 60
            and main_staleness > 35
            and not self.intel_controller.has(ThreatEvidenceKind.SPIRE_MUTA, now)
        ):
            self.intel_controller.observe(ThreatEvidenceKind.UNRESOLVED_TECH, now, 40, "Tech path unresolved")

        if enemy_race == Race.Zerg and muta_count > 0:
            self.intel_controller.observe(ThreatEvidenceKind.SPIRE_MUTA, now, 180, "Mutalisks confirmed")

        ground_flood = False
        if enemy_race == Race.Zerg:
            ground_flood = self.intel_controller.has(ThreatEvidenceKind.LING_FLOOD, now)
        elif enemy_race == Race.Protoss:
            ground_flood = self.cache.enemy({UnitTypeId.ZEALOT, UnitTypeId.ADEPT, UnitTypeId.STALKER}).amount >= 8
        else:
            ground_flood = self.cache.enemy({UnitTypeId.MARINE, UnitTypeId.MARAUDER, UnitTypeId.REAPER}).amount >= 10

        one_base_all_in = False
        if enemy_race == Race.Zerg:
            one_base_all_in = expansions <= 2 and now < 5.5 * 60 and (
                self.intel_controller.has(ThreatEvidenceKind.ROACH_BUST, now)
                or self.intel_controller.has(ThreatEvidenceKind.LING_FLOOD, now)
                or self.intel_controller.has(ThreatEvidenceKind.POOL_FIRST, now)
            )
        else:
            one_base_all_in = now < 5.5 * 60 and rush_build in {
                EnemyRushBuild.OneBaseRax,
                EnemyRushBuild.OneHatcheryAllIn,
                EnemyRushBuild.Marauders,
                EnemyRushBuild.AdeptRush,
                EnemyRushBuild.Zealots,
            }
        if one_base_all_in or self.build_detector.rush_detected and now < 6 * 60:
            self.intel_controller.observe(ThreatEvidenceKind.EARLY_PRESSURE, now, 75, "Early pressure detected")

        fast_expand = False
        if enemy_race == Race.Zerg:
            fast_expand = expansions >= 2 and now < 125
        elif enemy_race in {Race.Protoss, Race.Terran}:
            fast_expand = expansions >= 2 and now < 170

        greedy_third = expansions >= 3 and now < 5 * 60
        if greedy_third:
            self.intel_controller.observe(ThreatEvidenceKind.GREEDY_HATCH, now, 120, "Third base timing confirmed")

        ling_bane_muta = enemy_race == Race.Zerg and (
            self.intel_controller.has(ThreatEvidenceKind.SPIRE_MUTA, now)
            or self.cache.enemy({UnitTypeId.ZERGLING, UnitTypeId.BANELING, UnitTypeId.MUTALISK}).amount >= 6
        )

        evidence = self.intel_controller.active_evidence(now)
        return EnemyTechProfile(
            enemy_race=enemy_race,
            worker_rush=self.intel_controller.has(ThreatEvidenceKind.WORKER_RUSH, now),
            proxy=self.intel_controller.has(ThreatEvidenceKind.PROXY, now),
            one_base_all_in=one_base_all_in,
            fast_expand=fast_expand,
            fast_air=self.intel_controller.has(ThreatEvidenceKind.FAST_AIR, now),
            cloak_tech=self.intel_controller.has(ThreatEvidenceKind.CLOAK, now),
            greedy_third=greedy_third,
            ground_flood=ground_flood,
            early_pressure=self.intel_controller.has(ThreatEvidenceKind.EARLY_PRESSURE, now),
            tank_air_tvt=self.intel_controller.has(ThreatEvidenceKind.TANK_AIR_TVT, now),
            ling_bane_muta=ling_bane_muta,
            unresolved_tech=self.intel_controller.has(ThreatEvidenceKind.UNRESOLVED_TECH, now),
            pre_spire_suspected=self.intel_controller.has(ThreatEvidenceKind.PRE_SPIRE_SUSPECTED, now),
            main_tech_stale=main_staleness > 35,
            enemy_expansions=expansions,
            enemy_gases=gases,
            tvz_plan=self.intel_controller.tvz_plan(now),
            evidence=evidence,
        )
