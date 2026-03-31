from typing import Optional, Set

from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2
from sharpy.managers import ManagerBase
from sharpy.managers.core import ZoneManager
from sharpy.managers.extensions import BuildDetector
from sharpy.managers.extensions.build_detector import EnemyMacroBuild, EnemyRushBuild

from terranbot.strategy import (
    AdaptiveResponseState,
    EnemyTechProfile,
    TerranBuildId,
    TerranPhase,
    ThreatState,
    TransitionDecision,
    build_label,
    choose_opening,
    choose_transition,
    default_opening_for_race,
    phase_for_time,
    should_force_attack,
    should_hold_wall,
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

    async def start(self, knowledge: "Knowledge"):
        await super().start(knowledge)
        self.build_detector = knowledge.get_required_manager(BuildDetector)
        self.zone_manager = knowledge.get_required_manager(ZoneManager)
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
        self.enemy_profile = self._build_enemy_profile()
        phase = phase_for_time(self.ai.time)
        default_build = default_opening_for_race(self.ai.enemy_race)

        if not self.opening_locked:
            if not self._opening_committed():
                self.opening_build = choose_opening(default_build, self.enemy_profile)
                self.active_build = self.opening_build
            if self._opening_committed() or self.ai.time > 110 or self.enemy_profile.fast_expand or self.enemy_profile.early_pressure:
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

        threat_state = threat_state_for_profile(self.enemy_profile)
        cancel_greed = threat_state != ThreatState.ECONOMIC
        force_attack = should_force_attack(threat_state, self.ai.supply_used)
        hold_wall = should_hold_wall(threat_state, phase, self.ai.supply_used) and not force_attack
        need_detection = self.enemy_profile.cloak_tech or self.enemy_profile.unresolved_tech
        need_midgame_scout = phase != TerranPhase.OPENING and self._enemy_scout_staleness() > (
            35 if self.enemy_profile.unresolved_tech or self.ai.supply_used >= 120 else 60
        )
        need_anti_air = (
            self.enemy_profile.fast_air
            or self.enemy_profile.cloak_tech
            or self.enemy_profile.tank_air_tvt
            or self.enemy_profile.ling_bane_muta
        )
        take_fast_third = (
            (self.enemy_profile.fast_expand or self.enemy_profile.greedy_third)
            and not cancel_greed
            and not hold_wall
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
            force_attack=force_attack,
            need_midgame_scout=need_midgame_scout,
            bank_scans=need_detection or need_midgame_scout,
        )
        build_summary = f"{build_label(self.active_build)} [{build_label(self.opening_build)}]"
        self.knowledge.data_manager.set_build(build_summary)

    async def post_update(self):
        if self.response_state is None:
            return
        status = (
            f"Build {build_label(self.active_build)} | Opener {build_label(self.opening_build)} | "
            f"Phase {self.response_state.phase.value}\n"
            f"Threat {self.response_state.threat_state.value} | Scout {self.response_state.need_midgame_scout} | "
            f"Attack {self.response_state.force_attack} | AA {self.response_state.need_anti_air}"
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

    def _enemy_scout_staleness(self) -> float:
        if self.zone_manager is None:
            return 0

        best_staleness = 0.0
        for zone in self.zone_manager.enemy_expansion_zones[:5]:
            last_seen = max(zone.last_scouted_center, zone.last_scouted_mineral_line)
            staleness = self.ai.time - last_seen
            if zone.is_enemys:
                staleness += 15
            best_staleness = max(best_staleness, staleness)
        return best_staleness

    def _opening_committed(self) -> bool:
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

    def _build_enemy_profile(self) -> EnemyTechProfile:
        expansions = max(1, self._enemy_townhalls())
        gases = self._visible_enemy_gases()
        rush_build = self.build_detector.rush_build
        macro_build = self.build_detector.macro_build
        enemy_race = self.ai.enemy_race

        worker_rush = rush_build == EnemyRushBuild.WorkerRush and self.ai.time < 4 * 60
        proxy = rush_build in {
            EnemyRushBuild.ProxyRax,
            EnemyRushBuild.ProxyZealots,
            EnemyRushBuild.ProxyRobo,
            EnemyRushBuild.CannonRush,
        } and self.ai.time < 5 * 60
        one_base_all_in = rush_build in {
            EnemyRushBuild.OneBaseRax,
            EnemyRushBuild.OneHatcheryAllIn,
            EnemyRushBuild.RoachRush,
            EnemyRushBuild.Marauders,
            EnemyRushBuild.AdeptRush,
            EnemyRushBuild.Zealots,
            EnemyRushBuild.Pool12,
            EnemyRushBuild.PoolFirst,
            EnemyRushBuild.HatchPool15_14,
        } and self.ai.time < 6 * 60

        fast_expand = False
        if enemy_race == Race.Zerg:
            fast_expand = expansions >= 2 and self.ai.time < 125
        elif enemy_race in {Race.Protoss, Race.Terran}:
            fast_expand = expansions >= 2 and self.ai.time < 170

        greedy_third = expansions >= 3 and self.ai.time < 5 * 60

        fast_air = macro_build in {
            EnemyMacroBuild.BattleCruisers,
            EnemyMacroBuild.Banshees,
            EnemyMacroBuild.Tempests,
            EnemyMacroBuild.Carriers,
            EnemyMacroBuild.Mutalisks,
        }
        fast_air = fast_air or self.cache.enemy(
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

        cloak_tech = macro_build in {EnemyMacroBuild.Banshees, EnemyMacroBuild.DarkTemplars}
        cloak_tech = cloak_tech or self.cache.enemy(
            {UnitTypeId.DARKSHRINE, UnitTypeId.BANSHEE, UnitTypeId.GHOSTACADEMY}
        ).exists

        if enemy_race == Race.Zerg:
            ground_flood = self.cache.enemy({UnitTypeId.ZERGLING, UnitTypeId.BANELING}).amount >= 16 and expansions <= 2
        elif enemy_race == Race.Protoss:
            ground_flood = self.cache.enemy({UnitTypeId.ZEALOT, UnitTypeId.ADEPT, UnitTypeId.STALKER}).amount >= 8
        else:
            ground_flood = self.cache.enemy({UnitTypeId.MARINE, UnitTypeId.MARAUDER, UnitTypeId.REAPER}).amount >= 10

        tank_air_tvt = enemy_race == Race.Terran and self.cache.enemy(
            {
                UnitTypeId.SIEGETANK,
                UnitTypeId.SIEGETANKSIEGED,
                UnitTypeId.VIKINGFIGHTER,
                UnitTypeId.BANSHEE,
                UnitTypeId.RAVEN,
                UnitTypeId.BATTLECRUISER,
            }
        ).amount >= 3
        ling_bane_muta = enemy_race == Race.Zerg and self.cache.enemy(
            {UnitTypeId.ZERGLING, UnitTypeId.BANELING, UnitTypeId.MUTALISK}
        ).amount >= 6

        unresolved_tech = (
            enemy_race in {Race.Protoss, Race.Terran}
            and self.ai.time > 150
            and self.ai.time < 6 * 60
            and expansions <= 2
            and gases >= 2
            and not fast_air
            and not cloak_tech
            and not proxy
        )

        early_pressure = worker_rush or proxy or one_base_all_in or ground_flood or (
            self.build_detector.rush_detected and self.ai.time < 6 * 60
        )

        return EnemyTechProfile(
            enemy_race=enemy_race,
            worker_rush=worker_rush,
            proxy=proxy,
            one_base_all_in=one_base_all_in,
            fast_expand=fast_expand,
            fast_air=fast_air,
            cloak_tech=cloak_tech,
            greedy_third=greedy_third,
            ground_flood=ground_flood,
            early_pressure=early_pressure,
            tank_air_tvt=tank_air_tvt,
            ling_bane_muta=ling_bane_muta,
            unresolved_tech=unresolved_tech,
            enemy_expansions=expansions,
            enemy_gases=gases,
        )
