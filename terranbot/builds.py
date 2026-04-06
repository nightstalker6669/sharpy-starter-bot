from dataclasses import dataclass
from typing import Callable, Dict, Sequence, Tuple

from sc2.data import Race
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
    AdaptiveAirEscort,
    AdaptiveBioDrop,
    AdaptiveGasControl,
    AdaptiveMedivacSupport,
    AdaptiveMidgameScout,
    AdaptiveMineNetwork,
    AdaptiveOrbitalControl,
    AdaptiveStarportQueueControl,
    AdaptiveTvZHarass,
    AnchoredBuilding,
    LayoutBuildAddon,
    LayoutBuildStructure,
    WorkerRoleWatchdog,
)
from terranbot.intel import AdaptiveTerranIntelManager
from terranbot.layout import TerranLayoutManager
from terranbot.strategy import CombatPosture, TerranBuildId, TerranPhase, TvPPlan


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
            TerranBuildId.HELLION_BANSHEE: CanonicalBuildSpec(
                TerranBuildId.HELLION_BANSHEE,
                "Hellion-Banshee",
                (TerranBuildId.BIO, TerranBuildId.BIO_MINES),
            ),
            TerranBuildId.TWO_ONE_ONE: CanonicalBuildSpec(
                TerranBuildId.TWO_ONE_ONE, "2-1-1", (TerranBuildId.BIO, TerranBuildId.BIO_MINES, TerranBuildId.MECH)
            ),
            TerranBuildId.BIO: CanonicalBuildSpec(TerranBuildId.BIO, "Bio", (TerranBuildId.BIO, TerranBuildId.BIO_MINES)),
            TerranBuildId.BIO_MINES: CanonicalBuildSpec(TerranBuildId.BIO_MINES, "Bio Mines", (TerranBuildId.BIO_MINES,)),
            TerranBuildId.MECH: CanonicalBuildSpec(TerranBuildId.MECH, "Mech", (TerranBuildId.MECH,)),
            TerranBuildId.CC_FIRST: CanonicalBuildSpec(
                TerranBuildId.CC_FIRST, "CC First", (TerranBuildId.BIO, TerranBuildId.BIO_MINES, TerranBuildId.MECH)
            ),
            TerranBuildId.AIR: CanonicalBuildSpec(
                TerranBuildId.AIR,
                "1-1-1 Banshee",
                (TerranBuildId.BIO, TerranBuildId.BIO_MINES, TerranBuildId.MECH),
            ),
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
                AdaptiveTvZHarass(lambda: self.intel.state),
                AdaptiveStarportQueueControl(self.can_train_medivacs),
                AdaptiveAirEscort(lambda: self.intel.state),
                AdaptiveMedivacSupport(lambda: self.intel.state),
                AdaptiveMineNetwork(self.layout, lambda: self.intel.state),
                AdaptiveBioDrop(self.intel, lambda: self.intel.state),
                Step(None, SpeedMining(), lambda ai: ai.client.game_step > 5),
                ManTheBunkers(),
                Repair(),
                WorkerRoleWatchdog(),
                ContinueBuilding(),
                PlanZoneGatherTerran(),
                Step(lambda _: self.should_attack() and self.intel.state.active_build in {TerranBuildId.BIO, TerranBuildId.BIO_MINES}, bio_attack),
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
            Step(lambda _: self.opening_is(TerranBuildId.HELLION_BANSHEE), self.hellion_banshee_opening()),
            Step(lambda _: self.opening_is(TerranBuildId.TWO_ONE_ONE), self.two_one_one_opening()),
            Step(lambda _: self.opening_is(TerranBuildId.BIO), self.bio_opening()),
            Step(lambda _: self.opening_is(TerranBuildId.MECH), self.mech_opening()),
            Step(lambda _: self.opening_is(TerranBuildId.CC_FIRST), self.cc_first_opening()),
            Step(lambda _: self.opening_is(TerranBuildId.AIR), self.air_opening()),
        )

    def transition_registry(self) -> BuildOrder:
        return BuildOrder(
            Step(lambda _: self.active_is(TerranBuildId.BIO), self.bio_macro()),
            Step(lambda _: self.active_is(TerranBuildId.BIO_MINES), self.bio_mines_macro()),
            Step(lambda _: self.active_is(TerranBuildId.MECH), self.mech_macro()),
        )

    def reaction_package(self) -> BuildOrder:
        return BuildOrder(
            AnchoredBuilding(UnitTypeId.BUNKER, self.bunker_anchors, lambda: self.production().bunkers),
            Step(
                lambda _: self.production().engineering_bays >= 1,
                GridBuilding(UnitTypeId.ENGINEERINGBAY, 1),
            ),
            Step(
                lambda _: self.production().engineering_bays >= 2,
                GridBuilding(UnitTypeId.ENGINEERINGBAY, 2),
            ),
            AnchoredBuilding(UnitTypeId.MISSILETURRET, self.turret_anchors, lambda: self.production().missile_turrets, max_distance=12),
            Step(
                lambda _: self.production().raven_target >= 1,
                TerranUnit(UnitTypeId.RAVEN, 1, priority=True),
                skip_until=UnitReady(UnitTypeId.STARPORTTECHLAB, 1),
            ),
            Step(
                lambda _: self.production().raven_target >= 2,
                TerranUnit(UnitTypeId.RAVEN, 2, priority=True),
                skip_until=UnitReady(UnitTypeId.STARPORTTECHLAB, 1),
            ),
            Step(
                lambda _: self.production().viking_target >= 2,
                TerranUnit(UnitTypeId.VIKINGFIGHTER, 2, priority=True),
            ),
            Step(
                lambda _: self.production().viking_target >= 4,
                TerranUnit(UnitTypeId.VIKINGFIGHTER, 4, priority=True),
            ),
            Step(
                lambda _: self.production().viking_target >= 6,
                TerranUnit(UnitTypeId.VIKINGFIGHTER, 6, priority=True),
            ),
            Step(
                lambda _: self.production().viking_target >= 8,
                TerranUnit(UnitTypeId.VIKINGFIGHTER, 8, priority=True),
            ),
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
            Step(
                UnitReady(UnitTypeId.STARPORT, 1),
                TerranUnit(UnitTypeId.MEDIVAC, 2, priority=True),
                skip=lambda _: not self.can_train_medivacs(),
            ),
            TerranUnit(UnitTypeId.MARINE, 24),
        )

    def hellion_banshee_opening(self) -> BuildOrder:
        return BuildOrder(
            Step(Supply(13), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 1, self.wall_depots, priority=True)),
            Step(Supply(16), LayoutBuildStructure(UnitTypeId.BARRACKS, 1, self.wall_barracks, priority=True)),
            StepBuildGas(1, Supply(16)),
            TerranUnit(UnitTypeId.REAPER, 1, only_once=True, priority=True),
            Step(None, Expand(2, priority=True), skip=lambda _: self.intel.state.cancel_greed),
            Step(lambda _: self.intel.state.cancel_greed, CancelBuilding(UnitTypeId.COMMANDCENTER, 1)),
            Step(Supply(20), LayoutBuildStructure(UnitTypeId.SUPPLYDEPOT, 2, self.wall_depots, priority=True)),
            BuildGas(2),
            LayoutBuildStructure(UnitTypeId.FACTORY, 1, self.factory_slots, priority=True),
            Step(UnitReady(UnitTypeId.FACTORY, 1), LayoutBuildAddon(UnitTypeId.FACTORYREACTOR, UnitTypeId.FACTORY, 1, self.factory_slots)),
            LayoutBuildStructure(UnitTypeId.STARPORT, 1, self.starport_slots, priority=True),
            Step(UnitReady(UnitTypeId.STARPORT, 1), LayoutBuildAddon(UnitTypeId.STARPORTTECHLAB, UnitTypeId.STARPORT, 1, self.starport_slots)),
            Step(UnitReady(UnitTypeId.STARPORT, 1), LayoutBuildStructure(UnitTypeId.STARPORT, 2, self.starport_slots, priority=True)),
            Step(UnitReady(UnitTypeId.STARPORT, 2), LayoutBuildAddon(UnitTypeId.STARPORTREACTOR, UnitTypeId.STARPORT, 1, self.starport_slots)),
            Step(
                lambda _: self.intel.state.phase != TerranPhase.MIDGAME,
                TerranUnit(UnitTypeId.HELLION, 4, priority=True),
                skip_until=UnitReady(UnitTypeId.FACTORYREACTOR, 1),
            ),
            Step(
                lambda _: self.intel.state.phase != TerranPhase.MIDGAME and self.intel.enemy_profile.enemy_expansions >= 3,
                TerranUnit(UnitTypeId.HELLION, 6, priority=True),
                skip_until=UnitReady(UnitTypeId.FACTORYREACTOR, 1),
            ),
            Step(
                lambda _: self.intel.state.phase != TerranPhase.MIDGAME,
                TerranUnit(UnitTypeId.BANSHEE, 2, priority=True),
                skip_until=UnitReady(UnitTypeId.STARPORTTECHLAB, 1),
            ),
            Step(
                lambda _: self.intel.state.phase != TerranPhase.OPENING,
                TerranUnit(UnitTypeId.MEDIVAC, 2, priority=True),
                skip_until=UnitReady(UnitTypeId.STARPORTREACTOR, 1),
                skip=lambda _: not self.can_train_medivacs(),
            ),
            Step(UnitReady(UnitTypeId.FACTORY, 1), LayoutBuildStructure(UnitTypeId.BARRACKS, 2, self.barracks_slots, priority=True)),
            Step(UnitExists(UnitTypeId.BARRACKS, 2), LayoutBuildAddon(UnitTypeId.BARRACKSREACTOR, UnitTypeId.BARRACKS, 1, self.barracks_slots)),
            TerranUnit(UnitTypeId.MARINE, 20),
            Step(lambda _: self.intel.state.hold_wall, AnchoredBuilding(UnitTypeId.BUNKER, self.bunker_anchors, 1)),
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
            Step(
                UnitReady(UnitTypeId.STARPORTREACTOR, 1),
                TerranUnit(UnitTypeId.MEDIVAC, 2, priority=True),
                skip=lambda _: not self.can_train_medivacs(),
            ),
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
            LayoutBuildStructure(UnitTypeId.STARPORT, lambda: self.production().starports, self.starport_slots, priority=True),
            Step(UnitReady(UnitTypeId.STARPORT, 1), LayoutBuildAddon(UnitTypeId.STARPORTTECHLAB, UnitTypeId.STARPORT, 1, self.starport_slots)),
            Step(
                lambda _: self.production().starport_reactors >= 1,
                LayoutBuildAddon(UnitTypeId.STARPORTREACTOR, UnitTypeId.STARPORT, lambda: self.production().starport_reactors, self.starport_slots),
                skip_until=UnitReady(UnitTypeId.STARPORT, 2),
            ),
            Step(
                lambda _: self.production().banshee_target >= 2 and self.production().raven_target == 0,
                Tech(UpgradeId.BANSHEECLOAK, UnitTypeId.STARPORTTECHLAB),
                skip_until=UnitReady(UnitTypeId.STARPORTTECHLAB, 1),
            ),
            Step(
                lambda _: self.production().banshee_target >= 1,
                TerranUnit(UnitTypeId.BANSHEE, 1, only_once=True, priority=True),
                skip_until=UnitReady(UnitTypeId.STARPORT, 1),
            ),
            Step(
                lambda _: self.production().raven_target >= 1,
                TerranUnit(UnitTypeId.RAVEN, 1, priority=True),
                skip_until=UnitReady(UnitTypeId.STARPORTTECHLAB, 1),
            ),
            Step(
                lambda _: self.production().banshee_target >= 2,
                TerranUnit(UnitTypeId.BANSHEE, 2, priority=True),
                skip_until=UnitReady(UnitTypeId.STARPORTTECHLAB, 1),
            ),
            Step(
                lambda _: self.production().tank_target >= 1,
                TerranUnit(UnitTypeId.SIEGETANK, 1, priority=True),
                skip_until=UnitReady(UnitTypeId.FACTORYTECHLAB, 1),
            ),
            TerranUnit(UnitTypeId.MARINE, 20),
            Step(lambda _: self.intel.state.hold_wall, AnchoredBuilding(UnitTypeId.BUNKER, self.bunker_anchors, 1)),
        )

    def bio_macro(self) -> BuildOrder:
        return BuildOrder(
            LayoutBuildStructure(UnitTypeId.STARPORT, lambda: self.production().starports, self.starport_slots, priority=True),
            LayoutBuildAddon(UnitTypeId.STARPORTREACTOR, UnitTypeId.STARPORT, lambda: self.production().starport_reactors, self.starport_slots),
            LayoutBuildAddon(UnitTypeId.STARPORTTECHLAB, UnitTypeId.STARPORT, lambda: self.production().starport_techlabs, self.starport_slots),
            LayoutBuildStructure(UnitTypeId.BARRACKS, lambda: self.production().barracks, self.barracks_slots),
            LayoutBuildAddon(UnitTypeId.BARRACKSTECHLAB, UnitTypeId.BARRACKS, lambda: self.production().barracks_techlabs, self.barracks_slots),
            LayoutBuildAddon(UnitTypeId.BARRACKSREACTOR, UnitTypeId.BARRACKS, lambda: self.production().barracks_reactors, self.barracks_slots),
            BuildGas(4),
            Step(lambda _: self.intel.state.take_fast_third, Expand(3, priority=True)),
            Step(lambda _: self.production().take_fourth, Expand(4)),
            Step(UnitReady(UnitTypeId.BARRACKSTECHLAB, 1), Tech(UpgradeId.STIMPACK)),
            Step(UnitReady(UnitTypeId.BARRACKSTECHLAB, 1), Tech(UpgradeId.SHIELDWALL)),
            Step(UnitReady(UnitTypeId.ENGINEERINGBAY, 1), Tech(UpgradeId.TERRANINFANTRYWEAPONSLEVEL1)),
            Step(UnitReady(UnitTypeId.ENGINEERINGBAY, 1), Tech(UpgradeId.TERRANINFANTRYARMORSLEVEL1)),
            Step(TechReady(UpgradeId.TERRANINFANTRYWEAPONSLEVEL1, 0.6), GridBuilding(UnitTypeId.ARMORY, 1)),
            Step(UnitReady(UnitTypeId.ARMORY, 1), Tech(UpgradeId.TERRANINFANTRYWEAPONSLEVEL2)),
            Step(UnitReady(UnitTypeId.ARMORY, 1), Tech(UpgradeId.TERRANINFANTRYARMORSLEVEL2)),
            TerranUnit(UnitTypeId.SIEGETANK, 4, priority=True),
            Step(
                lambda _: self.production().medivac_min >= 2,
                TerranUnit(UnitTypeId.MEDIVAC, 2, priority=True),
                skip=lambda _: not self.can_train_medivacs(),
            ),
            Step(
                lambda _: self.production().medivac_min >= 4,
                TerranUnit(UnitTypeId.MEDIVAC, 4, priority=True),
                skip=lambda _: not self.can_train_medivacs(),
            ),
            Step(
                lambda _: self.production().medivac_min >= 6,
                TerranUnit(UnitTypeId.MEDIVAC, 6, priority=True),
                skip=lambda _: not self.can_train_medivacs(),
            ),
            TerranUnit(UnitTypeId.MARAUDER, 12, priority=True),
            TerranUnit(UnitTypeId.MARINE, 80),
        )

    def bio_mines_macro(self) -> BuildOrder:
        return BuildOrder(
            LayoutBuildStructure(UnitTypeId.FACTORY, lambda: self.production().factories, self.factory_slots, priority=True),
            LayoutBuildAddon(UnitTypeId.FACTORYTECHLAB, UnitTypeId.FACTORY, lambda: self.production().factory_techlabs, self.factory_slots),
            LayoutBuildAddon(UnitTypeId.FACTORYREACTOR, UnitTypeId.FACTORY, lambda: self.production().factory_reactors, self.factory_slots),
            LayoutBuildStructure(UnitTypeId.STARPORT, lambda: self.production().starports, self.starport_slots, priority=True),
            LayoutBuildAddon(UnitTypeId.STARPORTREACTOR, UnitTypeId.STARPORT, lambda: self.production().starport_reactors, self.starport_slots),
            LayoutBuildAddon(UnitTypeId.STARPORTTECHLAB, UnitTypeId.STARPORT, lambda: self.production().starport_techlabs, self.starport_slots),
            LayoutBuildStructure(UnitTypeId.BARRACKS, lambda: self.production().barracks, self.barracks_slots),
            LayoutBuildAddon(UnitTypeId.BARRACKSTECHLAB, UnitTypeId.BARRACKS, lambda: self.production().barracks_techlabs, self.barracks_slots),
            LayoutBuildAddon(UnitTypeId.BARRACKSREACTOR, UnitTypeId.BARRACKS, lambda: self.production().barracks_reactors, self.barracks_slots),
            BuildGas(4),
            Step(lambda _: self.intel.state.take_fast_third, Expand(3, priority=True)),
            Step(lambda _: self.production().take_fourth, Expand(4)),
            Step(UnitReady(UnitTypeId.BARRACKSTECHLAB, 1), Tech(UpgradeId.STIMPACK)),
            Step(UnitReady(UnitTypeId.BARRACKSTECHLAB, 1), Tech(UpgradeId.SHIELDWALL)),
            Step(UnitReady(UnitTypeId.ENGINEERINGBAY, 1), Tech(UpgradeId.TERRANINFANTRYWEAPONSLEVEL1)),
            Step(UnitReady(UnitTypeId.ENGINEERINGBAY, 1), Tech(UpgradeId.TERRANINFANTRYARMORSLEVEL1)),
            Step(TechReady(UpgradeId.TERRANINFANTRYWEAPONSLEVEL1, 0.6), GridBuilding(UnitTypeId.ARMORY, 1)),
            Step(UnitReady(UnitTypeId.ARMORY, 1), Tech(UpgradeId.TERRANINFANTRYWEAPONSLEVEL2)),
            Step(UnitReady(UnitTypeId.ARMORY, 1), Tech(UpgradeId.TERRANINFANTRYARMORSLEVEL2)),
            Step(lambda _: self.production().tank_target >= 1, TerranUnit(UnitTypeId.SIEGETANK, 1, priority=True)),
            Step(lambda _: self.production().tank_target >= 2, TerranUnit(UnitTypeId.SIEGETANK, 2, priority=True)),
            Step(lambda _: self.production().tank_target >= 4, TerranUnit(UnitTypeId.SIEGETANK, 4, priority=True)),
            Step(lambda _: self.production().widow_mine_target >= 2, TerranUnit(UnitTypeId.WIDOWMINE, 2, priority=True)),
            Step(lambda _: self.production().widow_mine_target >= 4, TerranUnit(UnitTypeId.WIDOWMINE, 4, priority=True)),
            Step(lambda _: self.production().widow_mine_target >= 6, TerranUnit(UnitTypeId.WIDOWMINE, 6, priority=True)),
            Step(lambda _: self.production().widow_mine_target >= 8, TerranUnit(UnitTypeId.WIDOWMINE, 8, priority=True)),
            Step(
                lambda _: self.production().medivac_min >= 2,
                TerranUnit(UnitTypeId.MEDIVAC, 2, priority=True),
                skip=lambda _: not self.can_train_medivacs(),
            ),
            Step(
                lambda _: self.production().medivac_min >= 4,
                TerranUnit(UnitTypeId.MEDIVAC, 4, priority=True),
                skip=lambda _: not self.can_train_medivacs(),
            ),
            Step(
                lambda _: self.production().medivac_min >= 6,
                TerranUnit(UnitTypeId.MEDIVAC, 6, priority=True),
                skip=lambda _: not self.can_train_medivacs(),
            ),
            Step(
                lambda _: self.production().medivac_min >= 8,
                TerranUnit(UnitTypeId.MEDIVAC, 8, priority=True),
                skip=lambda _: not self.can_train_medivacs(),
            ),
            Step(lambda _: self.production().marauder_target >= 8, TerranUnit(UnitTypeId.MARAUDER, 8, priority=True)),
            Step(lambda _: self.production().marauder_target >= 12, TerranUnit(UnitTypeId.MARAUDER, 12, priority=True)),
            TerranUnit(UnitTypeId.MARINE, 80),
            Step(lambda _: self.production().marine_target >= 96, TerranUnit(UnitTypeId.MARINE, 96)),
        )

    def mech_macro(self) -> BuildOrder:
        return BuildOrder(
            LayoutBuildStructure(UnitTypeId.FACTORY, lambda: self.production().factories, self.factory_slots),
            LayoutBuildStructure(UnitTypeId.STARPORT, lambda: self.production().starports, self.starport_slots),
            LayoutBuildAddon(UnitTypeId.FACTORYTECHLAB, UnitTypeId.FACTORY, lambda: self.production().factory_techlabs, self.factory_slots),
            LayoutBuildAddon(UnitTypeId.FACTORYREACTOR, UnitTypeId.FACTORY, lambda: self.production().factory_reactors, self.factory_slots),
            LayoutBuildAddon(UnitTypeId.STARPORTREACTOR, UnitTypeId.STARPORT, lambda: self.production().starport_reactors, self.starport_slots),
            BuildGas(6),
            Step(lambda _: self.intel.state.take_fast_third, Expand(3, priority=True)),
            Step(lambda _: self.production().take_fourth, Expand(4)),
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
        demand = self.production()
        return demand.gas_min, demand.gas_max

    def should_attack(self) -> bool:
        return self.intel.state.combat_posture in {
            CombatPosture.MOVE_OUT,
            CombatPosture.PRESSURE,
            CombatPosture.FINISH,
        }

    def production(self):
        return self.intel.state.production_demand

    def can_train_medivacs(self) -> bool:
        profile = self.intel.enemy_profile
        if profile.enemy_race != Race.Protoss:
            return True
        if profile.unresolved_tech and self.intel.ai.time >= 3.5 * 60:
            return False
        if profile.tvp_plan in {TvPPlan.DARK_TEMPLAR, TvPPlan.ORACLE_OPENING}:
            return self.intel.state.detection_ready
        if profile.tvp_plan == TvPPlan.SKYTOSS_PIVOT:
            ready_vikings = self.intel.cache.own({UnitTypeId.VIKINGFIGHTER, UnitTypeId.VIKINGASSAULT}).ready.amount
            ready_turrets = self.intel.cache.own(UnitTypeId.MISSILETURRET).ready.amount
            required_vikings = min(6, max(4, self.production().viking_target))
            required_turrets = min(4, max(2, self.production().missile_turrets))
            return ready_vikings >= required_vikings and ready_turrets >= required_turrets
        return True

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
