from dataclasses import dataclass
from typing import Callable, Dict, Sequence, Tuple

from sc2.ids.unit_typeid import UnitTypeId
from sc2.ids.upgrade_id import UpgradeId
from sc2.position import Point2
from sharpy.plans import BuildOrder, Step, StepBuildGas
from sharpy.plans.acts import ActUnit, ActUnitOnce, BuildGas, CancelBuilding, Expand, GridBuilding, MineOpenBlockedBase, Tech
from sharpy.plans.acts.terran import AutoDepot, MorphOrbitals, TerranUnit
from sharpy.plans.require import Minerals, Supply, TechReady, Time, UnitExists, UnitReady
from sharpy.plans.tactics import PlanCancelBuilding, PlanFinishEnemy, PlanWorkerOnlyDefense, PlanZoneAttack, PlanZoneDefense, Scout, ScoutLocation, SpeedMining, WorkerScout
from sharpy.plans.tactics.terran import ContinueBuilding, ExecuteAddonSwap, LowerDepots, ManTheBunkers, PlanZoneGatherTerran, Repair

from terranbot.acts import (
    AdaptiveGasControl,
    AdaptiveMidgameScout,
    AdaptiveOrbitalControl,
    AnchoredBuilding,
    LayoutBuildAddon,
    LayoutBuildStructure,
)
from terranbot.intel import AdaptiveTerranIntelManager
from terranbot.layout import TerranLayoutManager
from terranbot.strategy import TerranBuildId, TerranPhase, should_commit_attack


@dataclass(frozen=True)
class CanonicalBuildSpec:
    build_id: TerranBuildId
    label: str
    transitions: Tuple[TerranBuildId, ...]


class TerranBuildRegistry:
    def __init__(self, intel: AdaptiveTerranIntelManager, layout: TerranLayoutManager):
        self.intel = intel
        self.layout = layout
        self.specs: Dict[TerranBuildId, CanonicalBuildSpec] = {
            TerranBuildId.TWO_ONE_ONE: CanonicalBuildSpec(
                TerranBuildId.TWO_ONE_ONE, "2-1-1", (TerranBuildId.BIO, TerranBuildId.MECH)
            ),
            TerranBuildId.BIO: CanonicalBuildSpec(TerranBuildId.BIO, "Bio", (TerranBuildId.BIO,)),
            TerranBuildId.MECH: CanonicalBuildSpec(TerranBuildId.MECH, "Mech", (TerranBuildId.MECH,)),
            TerranBuildId.CC_FIRST: CanonicalBuildSpec(
                TerranBuildId.CC_FIRST, "CC First", (TerranBuildId.BIO, TerranBuildId.MECH)
            ),
            TerranBuildId.AIR: CanonicalBuildSpec(TerranBuildId.AIR, "1-1-1 Banshee", (TerranBuildId.BIO, TerranBuildId.MECH)),
        }

    def create_master_plan(self) -> BuildOrder:
        bio_attack = PlanZoneAttack(16)
        mech_attack = PlanZoneAttack(24)

        return BuildOrder(
            self.scv_plan(),
            self.common_macro_support(),
            self.opening_registry(),
            self.reaction_package(),
            self.transition_registry(),
            [
                MineOpenBlockedBase(),
                PlanCancelBuilding(),
                LowerDepots(),
                PlanWorkerOnlyDefense(),
                PlanZoneDefense(),
                Step(None, WorkerScout(), skip_until=UnitExists(UnitTypeId.SUPPLYDEPOT, 1)),
                Step(
                    None,
                    Scout(
                        UnitTypeId.REAPER,
                        1,
                        ScoutLocation.scout_enemy1(only_once=True),
                        ScoutLocation.scout_main(only_once=True),
                        ScoutLocation.scout_enemy2(only_once=True),
                    ),
                    skip_until=UnitExists(UnitTypeId.REAPER, 1),
                ),
                AdaptiveOrbitalControl(lambda: self.intel.state),
                AdaptiveMidgameScout(lambda: self.intel.state),
                Step(None, SpeedMining(), lambda ai: ai.client.game_step > 5),
                ManTheBunkers(),
                Repair(),
                ContinueBuilding(),
                PlanZoneGatherTerran(),
                Step(lambda _: self.should_attack() and self.intel.state.active_build == TerranBuildId.BIO, bio_attack),
                Step(lambda _: self.should_attack() and self.intel.state.active_build == TerranBuildId.MECH, mech_attack),
                Step(lambda _: self.should_attack(), PlanFinishEnemy()),
            ],
        )

    def common_macro_support(self) -> BuildOrder:
        return BuildOrder(
            [
                Step(None, MorphOrbitals(), skip_until=UnitReady(UnitTypeId.BARRACKS, 1)),
                Step(None, ActUnit(UnitTypeId.SCV, UnitTypeId.COMMANDCENTER, 22), skip=UnitExists(UnitTypeId.COMMANDCENTER, 2)),
                Step(None, ActUnit(UnitTypeId.SCV, UnitTypeId.COMMANDCENTER, 44), skip=UnitExists(UnitTypeId.COMMANDCENTER, 3)),
                Step(None, ActUnit(UnitTypeId.SCV, UnitTypeId.COMMANDCENTER, 72)),
            ],
            AdaptiveGasControl(self.gas_limits),
            AutoDepot(),
            ExecuteAddonSwap(),
        )

    def scv_plan(self) -> BuildOrder:
        return BuildOrder(
            Step(None, ActUnitOnce(UnitTypeId.SCV, UnitTypeId.COMMANDCENTER, 14), skip=UnitExists(UnitTypeId.SUPPLYDEPOT)),
            Step(None, ActUnitOnce(UnitTypeId.SCV, UnitTypeId.COMMANDCENTER, 16), skip=UnitReady(UnitTypeId.SUPPLYDEPOT)),
            Step(None, ActUnitOnce(UnitTypeId.SCV, UnitTypeId.COMMANDCENTER, 19), skip=UnitReady(UnitTypeId.BARRACKS)),
        )

    def opening_registry(self) -> BuildOrder:
        return BuildOrder(
            Step(lambda _: self.opening_is(TerranBuildId.TWO_ONE_ONE), self.two_one_one_opening()),
            Step(lambda _: self.opening_is(TerranBuildId.BIO), self.bio_opening()),
            Step(lambda _: self.opening_is(TerranBuildId.MECH), self.mech_opening()),
            Step(lambda _: self.opening_is(TerranBuildId.CC_FIRST), self.cc_first_opening()),
            Step(lambda _: self.opening_is(TerranBuildId.AIR), self.air_opening()),
        )

    def transition_registry(self) -> BuildOrder:
        return BuildOrder(
            Step(lambda _: self.active_is(TerranBuildId.BIO), self.bio_macro()),
            Step(lambda _: self.active_is(TerranBuildId.MECH), self.mech_macro()),
        )

    def reaction_package(self) -> BuildOrder:
        return BuildOrder(
            Step(lambda _: self.intel.state.hold_wall, AnchoredBuilding(UnitTypeId.BUNKER, self.bunker_anchors, 1)),
            Step(
                lambda _: self.intel.enemy_profile.cloak_tech or self.intel.enemy_profile.fast_air,
                GridBuilding(UnitTypeId.ENGINEERINGBAY, 1),
            ),
            Step(
                lambda _: self.intel.enemy_profile.cloak_tech or self.intel.enemy_profile.fast_air,
                AnchoredBuilding(UnitTypeId.MISSILETURRET, self.turret_anchors, 2),
            ),
            Step(UnitReady(UnitTypeId.STARPORTTECHLAB, 1), TerranUnit(UnitTypeId.RAVEN, 1, priority=True), skip=lambda _: not self.intel.state.need_detection),
            Step(lambda _: self.intel.state.need_anti_air, TerranUnit(UnitTypeId.VIKINGFIGHTER, 4, priority=True)),
        )

    def two_one_one_opening(self) -> BuildOrder:
        return BuildOrder(
            Step(Supply(13), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 1, self.wall_depots, priority=True)),
            Step(Supply(16), LayoutBuildStructure(UnitTypeId.BARRACKS, 1, self.wall_barracks, priority=True)),
            StepBuildGas(1, Supply(16)),
            TerranUnit(UnitTypeId.REAPER, 1, only_once=True, priority=True),
            Step(None, Expand(2, priority=True), skip=lambda _: self.intel.state.cancel_greed),
            Step(lambda _: self.intel.state.cancel_greed, CancelBuilding(UnitTypeId.COMMANDCENTER, 1)),
            Step(Supply(20), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 2, self.wall_depots, priority=True)),
            LayoutBuildStructure(UnitTypeId.BARRACKS, 2, self.barracks_slots, priority=True),
            LayoutBuildStructure(UnitTypeId.FACTORY, 1, self.factory_slots, priority=True),
            Step(UnitReady(UnitTypeId.BARRACKS, 2), LayoutBuildAddon(UnitTypeId.BARRACKSREACTOR, UnitTypeId.BARRACKS, 1, self.barracks_slots)),
            Step(UnitReady(UnitTypeId.FACTORY, 1), LayoutBuildAddon(UnitTypeId.FACTORYTECHLAB, UnitTypeId.FACTORY, 1, self.factory_slots)),
            LayoutBuildStructure(UnitTypeId.STARPORT, 1, self.starport_slots, priority=True),
            Step(UnitReady(UnitTypeId.STARPORT, 1), LayoutBuildAddon(UnitTypeId.STARPORTREACTOR, UnitTypeId.STARPORT, 1, self.starport_slots)),
            Step(UnitReady(UnitTypeId.FACTORYTECHLAB, 1), TerranUnit(UnitTypeId.SIEGETANK, 1, only_once=True, priority=True)),
            Step(UnitReady(UnitTypeId.STARPORT, 1), TerranUnit(UnitTypeId.MEDIVAC, 2, priority=True)),
            TerranUnit(UnitTypeId.MARINE, 24),
        )

    def bio_opening(self) -> BuildOrder:
        return BuildOrder(
            Step(Supply(13), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 1, self.wall_depots, priority=True)),
            Step(Supply(16), LayoutBuildStructure(UnitTypeId.BARRACKS, 1, self.wall_barracks, priority=True)),
            StepBuildGas(1, Supply(16)),
            TerranUnit(UnitTypeId.REAPER, 1, only_once=True, priority=True),
            Step(None, Expand(2, priority=True), skip=lambda _: self.intel.state.cancel_greed),
            Step(lambda _: self.intel.state.cancel_greed, CancelBuilding(UnitTypeId.COMMANDCENTER, 1)),
            Step(Supply(20), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 2, self.wall_depots, priority=True)),
            LayoutBuildStructure(UnitTypeId.FACTORY, 1, self.factory_slots, priority=True),
            LayoutBuildStructure(UnitTypeId.BARRACKS, 2, self.barracks_slots, priority=True),
            Step(UnitExists(UnitTypeId.BARRACKS, 2), LayoutBuildAddon(UnitTypeId.BARRACKSREACTOR, UnitTypeId.BARRACKS, 1, self.barracks_slots)),
            Step(UnitReady(UnitTypeId.FACTORY, 1), LayoutBuildAddon(UnitTypeId.FACTORYTECHLAB, UnitTypeId.FACTORY, 1, self.factory_slots)),
            LayoutBuildStructure(UnitTypeId.STARPORT, 1, self.starport_slots, priority=True),
            Step(UnitReady(UnitTypeId.STARPORT, 1), LayoutBuildAddon(UnitTypeId.STARPORTREACTOR, UnitTypeId.STARPORT, 1, self.starport_slots)),
            Step(UnitReady(UnitTypeId.FACTORYTECHLAB, 1), TerranUnit(UnitTypeId.SIEGETANK, 1, only_once=True)),
            Step(UnitReady(UnitTypeId.STARPORTREACTOR, 1), TerranUnit(UnitTypeId.MEDIVAC, 2, priority=True)),
            TerranUnit(UnitTypeId.MARINE, 16),
        )

    def mech_opening(self) -> BuildOrder:
        return BuildOrder(
            Step(Supply(13), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 1, self.wall_depots, priority=True)),
            Step(Supply(16), LayoutBuildStructure(UnitTypeId.BARRACKS, 1, self.wall_barracks, priority=True)),
            StepBuildGas(1, Supply(16)),
            TerranUnit(UnitTypeId.REAPER, 1, only_once=True, priority=True),
            Step(None, Expand(2, priority=True), skip=lambda _: self.intel.state.cancel_greed),
            Step(lambda _: self.intel.state.cancel_greed, CancelBuilding(UnitTypeId.COMMANDCENTER, 1)),
            Step(Supply(20), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 2, self.wall_depots, priority=True)),
            LayoutBuildStructure(UnitTypeId.FACTORY, 1, self.factory_slots, priority=True),
            Step(UnitReady(UnitTypeId.FACTORY, 1), LayoutBuildAddon(UnitTypeId.FACTORYTECHLAB, UnitTypeId.FACTORY, 1, self.factory_slots)),
            Step(
                UnitReady(UnitTypeId.FACTORYTECHLAB, 1),
                Tech(UpgradeId.CYCLONELOCKONDAMAGEUPGRADE, UnitTypeId.FACTORYTECHLAB),
            ),
            Step(UnitReady(UnitTypeId.FACTORYTECHLAB, 1), TerranUnit(UnitTypeId.CYCLONE, 2, priority=True)),
            TerranUnit(UnitTypeId.HELLION, 4),
            LayoutBuildStructure(UnitTypeId.STARPORT, 1, self.starport_slots, priority=True),
        )

    def cc_first_opening(self) -> BuildOrder:
        return BuildOrder(
            Step(Supply(13), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 1, self.wall_depots, priority=True)),
            Step(Supply(16), Expand(2, priority=True), skip=lambda _: self.intel.state.cancel_greed),
            Step(lambda _: self.intel.state.cancel_greed, CancelBuilding(UnitTypeId.COMMANDCENTER, 1)),
            Step(Supply(16), LayoutBuildStructure(UnitTypeId.BARRACKS, 1, self.wall_barracks, priority=True)),
            StepBuildGas(1, Supply(17)),
            Step(Supply(20), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 2, self.wall_depots, priority=True)),
            Step(lambda _: self.intel.state.hold_wall, AnchoredBuilding(UnitTypeId.BUNKER, self.bunker_anchors, 1)),
            LayoutBuildStructure(UnitTypeId.FACTORY, 1, self.factory_slots, priority=True),
            TerranUnit(UnitTypeId.MARINE, 8),
        )

    def air_opening(self) -> BuildOrder:
        return BuildOrder(
            Step(Supply(13), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 1, self.wall_depots, priority=True)),
            Step(Supply(16), LayoutBuildStructure(UnitTypeId.BARRACKS, 1, self.wall_barracks, priority=True)),
            StepBuildGas(1, Supply(16)),
            Step(None, Expand(2, priority=True), skip=lambda _: self.intel.state.cancel_greed),
            Step(lambda _: self.intel.state.cancel_greed, CancelBuilding(UnitTypeId.COMMANDCENTER, 1)),
            Step(Supply(20), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 2, self.wall_depots, priority=True)),
            BuildGas(2),
            LayoutBuildStructure(UnitTypeId.FACTORY, 1, self.factory_slots, priority=True),
            Step(UnitReady(UnitTypeId.FACTORY, 1), LayoutBuildAddon(UnitTypeId.FACTORYTECHLAB, UnitTypeId.FACTORY, 1, self.factory_slots)),
            LayoutBuildStructure(UnitTypeId.STARPORT, 1, self.starport_slots, priority=True),
            Step(UnitReady(UnitTypeId.STARPORT, 1), LayoutBuildAddon(UnitTypeId.STARPORTTECHLAB, UnitTypeId.STARPORT, 1, self.starport_slots)),
            Step(UnitReady(UnitTypeId.STARPORTTECHLAB, 1), Tech(UpgradeId.BANSHEECLOAK, UnitTypeId.STARPORTTECHLAB)),
            Step(UnitReady(UnitTypeId.STARPORT, 1), TerranUnit(UnitTypeId.BANSHEE, 2, priority=True)),
            TerranUnit(UnitTypeId.MARINE, 8),
            Step(lambda _: self.intel.state.hold_wall, AnchoredBuilding(UnitTypeId.BUNKER, self.bunker_anchors, 1)),
        )

    def bio_macro(self) -> BuildOrder:
        return BuildOrder(
            LayoutBuildStructure(UnitTypeId.STARPORT, 1, self.starport_slots, priority=True),
            LayoutBuildAddon(UnitTypeId.STARPORTREACTOR, UnitTypeId.STARPORT, 1, self.starport_slots),
            Step(Time(6 * 60), LayoutBuildStructure(UnitTypeId.STARPORT, 2, self.starport_slots)),
            LayoutBuildStructure(UnitTypeId.BARRACKS, 4, self.barracks_slots),
            Step(Time(6 * 60), LayoutBuildStructure(UnitTypeId.BARRACKS, 6, self.barracks_slots)),
            LayoutBuildAddon(UnitTypeId.BARRACKSTECHLAB, UnitTypeId.BARRACKS, 1, self.barracks_slots),
            LayoutBuildAddon(UnitTypeId.BARRACKSREACTOR, UnitTypeId.BARRACKS, 2, self.barracks_slots),
            Step(Time(6 * 60), LayoutBuildAddon(UnitTypeId.BARRACKSTECHLAB, UnitTypeId.BARRACKS, 2, self.barracks_slots)),
            Step(Time(6 * 60), LayoutBuildAddon(UnitTypeId.BARRACKSREACTOR, UnitTypeId.BARRACKS, 3, self.barracks_slots)),
            BuildGas(4),
            Step(lambda _: self.intel.state.take_fast_third, Expand(3, priority=True)),
            Step(Time(6 * 60), Expand(4)),
            Step(Time(6 * 60), GridBuilding(UnitTypeId.ENGINEERINGBAY, 2)),
            Step(UnitReady(UnitTypeId.BARRACKSTECHLAB, 1), Tech(UpgradeId.STIMPACK)),
            Step(UnitReady(UnitTypeId.BARRACKSTECHLAB, 1), Tech(UpgradeId.SHIELDWALL)),
            Step(UnitReady(UnitTypeId.ENGINEERINGBAY, 1), Tech(UpgradeId.TERRANINFANTRYWEAPONSLEVEL1)),
            Step(UnitReady(UnitTypeId.ENGINEERINGBAY, 1), Tech(UpgradeId.TERRANINFANTRYARMORSLEVEL1)),
            Step(TechReady(UpgradeId.TERRANINFANTRYWEAPONSLEVEL1, 0.6), GridBuilding(UnitTypeId.ARMORY, 1)),
            Step(UnitReady(UnitTypeId.ARMORY, 1), Tech(UpgradeId.TERRANINFANTRYWEAPONSLEVEL2)),
            Step(UnitReady(UnitTypeId.ARMORY, 1), Tech(UpgradeId.TERRANINFANTRYARMORSLEVEL2)),
            TerranUnit(UnitTypeId.SIEGETANK, 4, priority=True),
            TerranUnit(UnitTypeId.MEDIVAC, 8, priority=True),
            TerranUnit(UnitTypeId.MARAUDER, 12, priority=True),
            TerranUnit(UnitTypeId.MARINE, 80),
        )

    def mech_macro(self) -> BuildOrder:
        return BuildOrder(
            LayoutBuildStructure(UnitTypeId.FACTORY, 4, self.factory_slots),
            LayoutBuildStructure(UnitTypeId.STARPORT, 2, self.starport_slots),
            LayoutBuildAddon(UnitTypeId.FACTORYTECHLAB, UnitTypeId.FACTORY, 2, self.factory_slots),
            LayoutBuildAddon(UnitTypeId.FACTORYREACTOR, UnitTypeId.FACTORY, 1, self.factory_slots),
            LayoutBuildAddon(UnitTypeId.STARPORTREACTOR, UnitTypeId.STARPORT, 1, self.starport_slots),
            BuildGas(6),
            Step(lambda _: self.intel.state.take_fast_third, Expand(3, priority=True)),
            Step(Time(6 * 60), Expand(4)),
            GridBuilding(UnitTypeId.ARMORY, 1),
            Step(
                UnitReady(UnitTypeId.FACTORYTECHLAB, 1),
                Tech(UpgradeId.CYCLONELOCKONDAMAGEUPGRADE, UnitTypeId.FACTORYTECHLAB),
            ),
            Step(UnitReady(UnitTypeId.FACTORYTECHLAB, 2), Tech(UpgradeId.HIGHCAPACITYBARRELS, UnitTypeId.FACTORYTECHLAB)),
            Step(UnitReady(UnitTypeId.ARMORY, 1), Tech(UpgradeId.TERRANVEHICLEWEAPONSLEVEL1)),
            TerranUnit(UnitTypeId.SIEGETANK, 8, priority=True),
            TerranUnit(UnitTypeId.CYCLONE, 6, priority=True),
            TerranUnit(UnitTypeId.HELLION, 20),
            Step(Minerals(450), LayoutBuildStructure(UnitTypeId.FACTORY, 6, self.factory_slots)),
        )

    def opening_is(self, build_id: TerranBuildId) -> bool:
        return self.intel.state.opening_build == build_id

    def active_is(self, build_id: TerranBuildId) -> bool:
        return self.intel.state.active_build == build_id

    def gas_limits(self):
        state = self.intel.state
        if state.active_build == TerranBuildId.MECH:
            return 4, 8
        if state.opening_build == TerranBuildId.AIR and state.phase == TerranPhase.OPENING:
            return 3, 6
        if state.opening_build == TerranBuildId.TWO_ONE_ONE and state.phase == TerranPhase.OPENING:
            return 2, 4
        if state.opening_build == TerranBuildId.CC_FIRST and state.phase == TerranPhase.OPENING:
            return 1, 3
        if state.need_detection:
            return 3, 7
        return 2, 6

    def should_attack(self) -> bool:
        state = self.intel.state
        bio_frontline = self.intel.cache.own({UnitTypeId.MARINE, UnitTypeId.MARAUDER}).amount
        mech_frontline = self.intel.cache.own(
            {UnitTypeId.HELLION, UnitTypeId.CYCLONE, UnitTypeId.SIEGETANK, UnitTypeId.SIEGETANKSIEGED}
        ).amount
        medivacs = self.intel.cache.own(UnitTypeId.MEDIVAC).amount

        return should_commit_attack(
            active_build=state.active_build,
            phase=state.phase,
            threat_state=state.threat_state,
            hold_wall=state.hold_wall,
            force_attack=state.force_attack,
            supply_used=self.intel.ai.supply_used,
            frontline_units=bio_frontline if state.active_build == TerranBuildId.BIO else mech_frontline,
            medivac_count=medivacs,
        )

    def wall_depots(self) -> Sequence[Point2]:
        if not self.layout.ready:
            return ()
        return self.layout.profile.wall_depots

    def wall_barracks(self) -> Sequence[Point2]:
        if not self.layout.ready or self.layout.profile.wall_barracks is None:
            return ()
        return (self.layout.profile.wall_barracks,)

    def barracks_slots(self) -> Sequence[Point2]:
        return self.layout.production_slots(UnitTypeId.BARRACKS)

    def factory_slots(self) -> Sequence[Point2]:
        return self.layout.production_slots(UnitTypeId.FACTORY)

    def starport_slots(self) -> Sequence[Point2]:
        return self.layout.production_slots(UnitTypeId.STARPORT)

    def bunker_anchors(self) -> Sequence[Point2]:
        if not self.layout.ready:
            return ()
        return self.layout.profile.bunker_positions

    def turret_anchors(self) -> Sequence[Point2]:
        if not self.layout.ready:
            return ()
        return self.layout.profile.turret_positions
