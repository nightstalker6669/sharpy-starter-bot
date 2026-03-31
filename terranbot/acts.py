from typing import Callable, Optional, Sequence, Tuple

from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2
from sc2.unit import Unit
from sharpy.managers.core.roles import UnitTask
from sharpy.plans.acts import ActBase
from sharpy.plans.acts.grid_building import GridBuilding
from sharpy.plans.tactics import DistributeWorkers

from terranbot.strategy import AdaptiveResponseState, TerranBuildId, TerranPhase, ThreatState


class LayoutBuildStructure(ActBase):
    def __init__(
        self,
        unit_type: UnitTypeId,
        to_count: int,
        slots_provider: Callable[[], Sequence[Point2]],
        priority: bool = False,
        fallback_to_grid: bool = True,
    ):
        super().__init__()
        self.unit_type = unit_type
        self.to_count = to_count
        self.slots_provider = slots_provider
        self.priority = priority
        self.builder_tag: Optional[int] = None
        self.fallback_to_grid = fallback_to_grid
        self.grid_fallback: Optional[GridBuilding] = None

    async def start(self, knowledge: "Knowledge"):
        await super().start(knowledge)
        if self.fallback_to_grid:
            self.grid_fallback = GridBuilding(self.unit_type, self.to_count, priority=self.priority)
            await self.start_component(self.grid_fallback, knowledge)

    async def execute(self) -> bool:
        if self.get_count(self.unit_type, include_pending=False, include_not_ready=True) >= self.to_count:
            self._clear_worker()
            return True

        slots = tuple(self.slots_provider())
        target = self._next_target(slots)
        if target is None:
            self._clear_worker()
            if self.grid_fallback is not None:
                self.grid_fallback.to_count = self.to_count
                return await self.grid_fallback.execute()
            return False

        worker = self.get_worker_builder(target, self.builder_tag)
        if worker is None:
            self._clear_worker()
            return False

        unit_data = self.ai._game_data.units[self.unit_type.value]
        cost = self.ai._game_data.calculate_ability_cost(unit_data.creation_ability)

        if not self.knowledge.can_afford(self.unit_type):
            self.knowledge.reserve(cost.minerals, cost.vespene)
            self._clear_worker()
            return False

        self._set_worker(worker)
        if not self.has_build_order(worker):
            worker.build(self.unit_type, target)

        return False

    def _clear_worker(self):
        if self.builder_tag is not None:
            self.roles.clear_task(self.builder_tag)
            self.builder_tag = None

    def _next_target(self, slots: Sequence[Point2]) -> Optional[Point2]:
        desired_slots = slots[: self.to_count]
        if not desired_slots:
            return None

        own_units = self.cache.own(self.unit_type)
        if self.unit_type == UnitTypeId.SUPPLYDEPOT:
            own_units = self.cache.own(
                {UnitTypeId.SUPPLYDEPOT, UnitTypeId.SUPPLYDEPOTLOWERED, UnitTypeId.SUPPLYDEPOTDROP}
            )

        pending_positions = self.pending_building_positions(self.unit_type)
        for slot in desired_slots:
            if own_units.closer_than(1.5, slot).exists:
                continue
            if any(position.distance_to(slot) < 1.5 for position in pending_positions):
                continue
            return slot
        return None

    def _set_worker(self, worker: Unit):
        self.roles.set_task(UnitTask.Building, worker)
        self.builder_tag = worker.tag


class AnchoredBuilding(ActBase):
    def __init__(
        self,
        unit_type: UnitTypeId,
        anchors_provider: Callable[[], Sequence[Point2]],
        to_count: int = 1,
        max_distance: int = 8,
    ):
        super().__init__()
        self.unit_type = unit_type
        self.anchors_provider = anchors_provider
        self.to_count = to_count
        self.max_distance = max_distance
        self.builder_tag: Optional[int] = None

    async def execute(self) -> bool:
        anchors = tuple(self.anchors_provider())
        desired_anchors = anchors[: self.to_count]
        if not desired_anchors:
            return True

        for anchor in desired_anchors:
            nearby = self.cache.own(self.unit_type).closer_than(5, anchor)
            pending = [position for position in self.pending_building_positions(self.unit_type) if position.distance_to(anchor) < 5]
            if nearby.exists or pending:
                continue

            if not self.knowledge.can_afford(self.unit_type):
                cost = self.ai._game_data.calculate_ability_cost(self.ai._game_data.units[self.unit_type.value].creation_ability)
                self.knowledge.reserve(cost.minerals, cost.vespene)
                return False

            worker = self.get_worker_builder(anchor, self.builder_tag)
            if worker is None:
                return False

            placement = await self.ai.find_placement(self.unit_type, anchor, self.max_distance)
            if placement is None:
                return False
            self.roles.set_task(UnitTask.Building, worker)
            self.builder_tag = worker.tag
            worker.build(self.unit_type, placement)
            return False

        return True


class LayoutBuildAddon(ActBase):
    def __init__(
        self,
        addon_type: UnitTypeId,
        parent_type: UnitTypeId,
        to_count: int,
        slots_provider: Optional[Callable[[], Sequence[Point2]]] = None,
    ):
        super().__init__()
        self.addon_type = addon_type
        self.parent_type = parent_type
        self.to_count = to_count
        self.slots_provider = slots_provider

    async def execute(self) -> bool:
        if self.get_count(self.addon_type, include_pending=False, include_not_ready=True) >= self.to_count:
            return True

        if not self.knowledge.can_afford(self.addon_type):
            cost = self.ai._game_data.calculate_ability_cost(self.ai._game_data.units[self.addon_type.value].creation_ability)
            self.knowledge.reserve(cost.minerals, cost.vespene)
            return False

        allowed_slots = tuple(self.slots_provider()) if self.slots_provider is not None else ()
        builders = self.cache.own(self.parent_type).ready.idle
        if allowed_slots:
            builders = builders.sorted_by_distance_to(allowed_slots[0])

        for builder in builders:
            if builder.add_on_tag != 0 or self.has_build_order(builder):
                continue
            if allowed_slots and not any(builder.position.distance_to(slot) < 1 for slot in allowed_slots):
                continue

            center = builder.position.offset(Point2((2.5, -0.5)))
            if await self.ai.find_placement(UnitTypeId.SUPPLYDEPOT, center, 0, False):
                builder.build(self.addon_type)
                return False

        return False


class AdaptiveGasControl(ActBase):
    def __init__(self, gas_limits_provider: Callable[[], Tuple[Optional[int], Optional[int]]]):
        super().__init__()
        self.gas_limits_provider = gas_limits_provider
        self.distribute_workers = DistributeWorkers()

    async def start(self, knowledge: "Knowledge"):
        await super().start(knowledge)
        await self.start_component(self.distribute_workers, knowledge)

    async def execute(self) -> bool:
        min_gas, max_gas = self.gas_limits_provider()
        self.distribute_workers.min_gas = min_gas
        self.distribute_workers.max_gas = max_gas
        return await self.distribute_workers.execute()


class AdaptiveMidgameScout(ActBase):
    def __init__(self, state_provider: Callable[[], AdaptiveResponseState], interval: int = 40):
        super().__init__()
        self.state_provider = state_provider
        self.interval = interval
        self.scout_tag: Optional[int] = None
        self.last_command = 0.0

    async def execute(self) -> bool:
        state = self.state_provider()
        if state.phase == TerranPhase.OPENING or state.threat_state == ThreatState.EMERGENCY:
            self._release_scout()
            return True

        scout = self._current_scout()
        target = self._target()
        if target is None:
            return True

        if scout is None:
            scout = self._select_scout(target, state)
        if scout is None:
            return True

        self.roles.set_task(UnitTask.Scouting, scout)
        self.roles.refresh_task(scout)
        self.scout_tag = scout.tag

        command_interval = 10 if state.need_midgame_scout else self.interval
        if self.ai.time > self.last_command + command_interval or scout.distance_to(target) < 7:
            scout.move(target)
            self.last_command = self.ai.time

        return True

    def _current_scout(self) -> Optional[Unit]:
        if self.scout_tag is None:
            return None
        scout = self.roles.get_unit_by_tag_from_task(self.scout_tag, UnitTask.Scouting)
        if scout is None:
            self.scout_tag = None
        return scout

    def _release_scout(self):
        if self.scout_tag is not None:
            self.roles.clear_task(self.scout_tag)
            self.scout_tag = None

    def _select_scout(self, target: Point2, state: AdaptiveResponseState) -> Optional[Unit]:
        candidates = self.roles.free_units.of_type(
            {UnitTypeId.REAPER, UnitTypeId.HELLION, UnitTypeId.CYCLONE, UnitTypeId.VIKINGFIGHTER, UnitTypeId.MARINE}
        )
        if state.active_build == TerranBuildId.BIO and self.cache.own(UnitTypeId.MARINE).amount <= 16:
            candidates = candidates.exclude_type(UnitTypeId.MARINE)
        if state.active_build == TerranBuildId.MECH and self.cache.own(UnitTypeId.HELLION).amount <= 4:
            candidates = candidates.exclude_type(UnitTypeId.HELLION)
        if not candidates.exists:
            return None
        return candidates.closest_to(target)

    def _target(self) -> Optional[Point2]:
        best_zone = None
        best_score = -1.0
        for zone in self.zone_manager.enemy_expansion_zones[:5]:
            last_seen = max(zone.last_scouted_center, zone.last_scouted_mineral_line)
            score = self.ai.time - last_seen
            if zone.is_enemys:
                score += 20
            if score > best_score:
                best_score = score
                best_zone = zone
        if best_zone is None:
            return None
        return best_zone.center_location.towards(best_zone.gather_point, 4)


class AdaptiveOrbitalControl(ActBase):
    def __init__(self, state_provider: Callable[[], AdaptiveResponseState], scan_interval: int = 60):
        super().__init__()
        self.state_provider = state_provider
        self.scan_interval = scan_interval
        self.last_scan = 0.0

    async def execute(self) -> bool:
        state = self.state_provider()
        orbitals = self.ai.structures(UnitTypeId.ORBITALCOMMAND).ready
        if not orbitals.exists:
            return True

        if state.need_detection and self.ai.time > self.last_scan + 25:
            if self._scan_enemy(orbitals):
                return True

        if state.need_midgame_scout and self.ai.time > self.last_scan + 30:
            if self._scan_enemy(orbitals):
                return True

        if state.phase != TerranPhase.OPENING and self.ai.time > self.last_scan + self.scan_interval:
            self._scan_enemy(orbitals)

        energy_bank = 50 if state.bank_scans else 0
        for orbital in orbitals:
            if orbital.energy < energy_bank + 50:
                continue
            mule_target = self._mule_target()
            if mule_target is not None:
                orbital(AbilityId.CALLDOWNMULE_CALLDOWNMULE, mule_target)
        return True

    def _scan_enemy(self, orbitals) -> bool:
        scan_target = self._scan_target()
        if scan_target is None:
            return False
        for orbital in orbitals:
            if orbital.energy >= 50:
                orbital(AbilityId.SCANNERSWEEP_SCAN, scan_target)
                self.last_scan = self.ai.time
                return True
        return False

    def _scan_target(self) -> Optional[Point2]:
        current_zone = None
        best_score = -1.0
        for zone in self.zone_manager.enemy_expansion_zones:
            score = self.ai.time - zone.last_scouted_center
            if zone.is_enemys:
                score += 30
            if score > best_score:
                best_score = score
                current_zone = zone
        if current_zone is None:
            return None
        return current_zone.center_location.towards(current_zone.gather_point, 4)

    def _mule_target(self) -> Optional[Unit]:
        for zone in self.zone_manager.our_zones:
            if (
                zone.is_ours
                and not zone.is_under_attack
                and zone.our_townhall is not None
                and zone.our_townhall.is_ready
                and zone.mineral_fields.exists
            ):
                return zone.mineral_fields.random
        return None
