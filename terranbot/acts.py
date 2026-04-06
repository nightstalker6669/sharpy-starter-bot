from dataclasses import replace
from typing import Callable, Optional, Sequence, Tuple, Union

from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2
from sc2.unit import Unit
from sc2.data import Race
from sharpy.managers.core.roles import UnitTask
from sharpy.plans.acts import ActBase
from sharpy.plans.acts.grid_building import GridBuilding
from sharpy.plans.tactics import DistributeWorkers

from terranbot.strategy import (
    AdaptiveResponseState,
    CombatPosture,
    DropDirective,
    DropMission,
    DropPhase,
    DropTargetKind,
    HarassDirective,
    ScoutDirective,
    TerranBuildId,
    TerranPhase,
    ThreatState,
    TvPPlan,
    is_bio_style_build,
    should_release_builder,
)
from terranbot.layout import TerranLayoutManager

CountProvider = Union[int, Callable[[], int]]
ZERG_TOWNHALLS = {UnitTypeId.HATCHERY, UnitTypeId.LAIR, UnitTypeId.HIVE}
DROP_HARD_AA_TYPES = {UnitTypeId.MUTALISK, UnitTypeId.HYDRALISK, UnitTypeId.SPORECRAWLER}
DROP_MARINE_COUNT = 8
BIO_SUPPORT_TYPES = {UnitTypeId.MARINE, UnitTypeId.MARAUDER, UnitTypeId.SIEGETANK, UnitTypeId.SIEGETANKSIEGED}
AIR_ESCORT_TYPES = {UnitTypeId.VIKINGFIGHTER, UnitTypeId.VIKINGASSAULT, UnitTypeId.RAVEN}
MINE_TYPES = {UnitTypeId.WIDOWMINE, UnitTypeId.WIDOWMINEBURROWED}


def _unique_positions(points: Sequence[Point2]) -> Tuple[Point2, ...]:
    ordered: list[Point2] = []
    for point in points:
        if point not in ordered:
            ordered.append(point)
    return tuple(ordered)


def _safe_pending_building_positions(act: ActBase, unit_type: UnitTypeId) -> list[Point2]:
    positions: list[Point2] = []
    creation_ability = act.ai._game_data.units[unit_type.value].creation_ability
    for worker in act.ai.workers:
        for order in worker.orders:
            if order.ability.id != creation_ability.id:
                continue
            target = order.target
            if hasattr(target, "x") and hasattr(target, "y"):
                positions.append(Point2.from_proto(target))
            elif isinstance(target, Point2):
                positions.append(target)
    return positions


def _enemy_zone_center_target(zone_manager, index: int) -> Optional[Point2]:
    if index >= len(zone_manager.enemy_expansion_zones):
        return None
    zone = zone_manager.enemy_expansion_zones[index]
    return zone.center_location.towards(zone.gather_point, 4)


def _enemy_zone_mineral_target(zone_manager, index: int) -> Optional[Point2]:
    if index >= len(zone_manager.enemy_expansion_zones):
        return None
    zone = zone_manager.enemy_expansion_zones[index]
    return zone.center_location.towards(zone.behind_mineral_position_center, 3)


def _outer_enemy_zone(zone_manager, now: float):
    best_zone = None
    best_score = -1.0
    for zone in zone_manager.enemy_expansion_zones[3:]:
        last_seen = max(zone.last_scouted_center, zone.last_scouted_mineral_line)
        score = now - last_seen
        if zone.is_enemys:
            score += 40
        if score > best_score:
            best_score = score
            best_zone = zone
    return best_zone


def _drop_target_point(zone_manager, now: float, target: DropTargetKind) -> Optional[Point2]:
    if target == DropTargetKind.THIRD_MINERAL:
        return _enemy_zone_mineral_target(zone_manager, 2)
    if target == DropTargetKind.OUTER_EXPANSION:
        zone = _outer_enemy_zone(zone_manager, now)
        if zone is None:
            return None
        return zone.center_location.towards(zone.behind_mineral_position_center, 3)
    if target == DropTargetKind.MAIN_MINERAL:
        return _enemy_zone_mineral_target(zone_manager, 0)
    return None


def _drop_refresh_requested(state: AdaptiveResponseState) -> bool:
    return state.drop_enabled and state.drop_phase == DropPhase.NONE and state.drop_status.lower().startswith("refresh")


def _natural_release_point(zone_manager) -> Optional[Point2]:
    if len(zone_manager.our_zones) > 1:
        natural = zone_manager.our_zones[1]
        return natural.center_location.towards(natural.gather_point, 3)
    if zone_manager.our_zones:
        return zone_manager.our_zones[0].center_location
    return None


def _stage_point(ai, fallback: Point2, target: Point2) -> Point2:
    playable = ai.game_info.playable_area
    map_center = ai.game_info.map_center
    edge_x = playable.x + 4 if target.x < map_center.x else playable.right - 4
    edge_y = min(max(target.y, playable.y + 4), playable.top - 4)
    edge = Point2((edge_x, edge_y))
    return fallback.towards(edge, min(14, fallback.distance_to(edge)))


def _largest_unit_cluster(units: Sequence[Unit], radius: float = 12) -> list[Unit]:
    units = list(units)
    if not units:
        return []

    by_tag = {unit.tag: unit for unit in units}
    neighbors: dict[int, set[int]] = {unit.tag: set() for unit in units}
    for index, first in enumerate(units):
        for second in units[index + 1:]:
            if first.distance_to(second) > radius:
                continue
            neighbors[first.tag].add(second.tag)
            neighbors[second.tag].add(first.tag)

    seen: set[int] = set()
    best: list[Unit] = []
    for unit in units:
        if unit.tag in seen:
            continue
        component: list[Unit] = []
        stack = [unit.tag]
        seen.add(unit.tag)
        while stack:
            current = stack.pop()
            component.append(by_tag[current])
            for neighbor in neighbors[current]:
                if neighbor in seen:
                    continue
                seen.add(neighbor)
                stack.append(neighbor)
        if len(component) > len(best):
            best = component
    return best


def _cluster_center(units: Sequence[Unit]) -> Optional[Point2]:
    units = list(units)
    if not units:
        return None
    x = sum(unit.position.x for unit in units) / len(units)
    y = sum(unit.position.y for unit in units) / len(units)
    return Point2((x, y))


class LayoutBuildStructure(ActBase):
    def __init__(
        self,
        unit_type: UnitTypeId,
        to_count: CountProvider,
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
            self.grid_fallback = GridBuilding(self.unit_type, self._target_count(), priority=self.priority)
            await self.start_component(self.grid_fallback, knowledge)

    async def execute(self) -> bool:
        target_count = self._target_count()
        if self.get_count(self.unit_type, include_pending=False, include_not_ready=True) >= target_count:
            self._clear_worker()
            return True

        slots = tuple(self.slots_provider())
        target = self._next_target(slots, target_count)
        if target is None:
            self._clear_worker()
            if self.grid_fallback is not None:
                self.grid_fallback.to_count = target_count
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

    def _target_count(self) -> int:
        if callable(self.to_count):
            return self.to_count()
        return self.to_count

    def _clear_worker(self):
        if self.builder_tag is not None:
            self.roles.clear_task(self.builder_tag)
            self.builder_tag = None

    def _next_target(self, slots: Sequence[Point2], target_count: int) -> Optional[Point2]:
        desired_slots = slots[:target_count]
        if not desired_slots:
            return None

        own_units = self.cache.own(self.unit_type)
        if self.unit_type == UnitTypeId.SUPPLYDEPOT:
            own_units = self.cache.own(
                {UnitTypeId.SUPPLYDEPOT, UnitTypeId.SUPPLYDEPOTLOWERED, UnitTypeId.SUPPLYDEPOTDROP}
            )

        pending_positions = _safe_pending_building_positions(self, self.unit_type)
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
        to_count: CountProvider = 1,
        max_distance: int = 8,
    ):
        super().__init__()
        self.unit_type = unit_type
        self.anchors_provider = anchors_provider
        self.to_count = to_count
        self.max_distance = max_distance
        self.builder_tag: Optional[int] = None

    async def execute(self) -> bool:
        target_count = self._target_count()
        anchors = tuple(self.anchors_provider())
        desired_anchors = anchors[:target_count]
        if not desired_anchors:
            self._clear_worker()
            return True

        missing_anchor = False
        for anchor in desired_anchors:
            nearby = self.cache.own(self.unit_type).closer_than(5, anchor)
            pending = [position for position in _safe_pending_building_positions(self, self.unit_type) if position.distance_to(anchor) < 5]
            if nearby.exists or pending:
                continue
            missing_anchor = True

            if not self.knowledge.can_afford(self.unit_type):
                cost = self.ai._game_data.calculate_ability_cost(self.ai._game_data.units[self.unit_type.value].creation_ability)
                self.knowledge.reserve(cost.minerals, cost.vespene)
                self._clear_worker()
                return False

            worker = self.get_worker_builder(anchor, self.builder_tag)
            if worker is None:
                continue

            placement = await self.ai.find_placement(self.unit_type, anchor, self.max_distance)
            if placement is None:
                continue
            self.roles.set_task(UnitTask.Building, worker)
            self.builder_tag = worker.tag
            worker.build(self.unit_type, placement)
            return False

        self._clear_worker()
        return not missing_anchor

    def _target_count(self) -> int:
        if callable(self.to_count):
            return self.to_count()
        return self.to_count

    def _clear_worker(self):
        if self.builder_tag is not None:
            self.roles.clear_task(self.builder_tag)
            self.builder_tag = None


class LayoutBuildAddon(ActBase):
    def __init__(
        self,
        addon_type: UnitTypeId,
        parent_type: UnitTypeId,
        to_count: CountProvider,
        slots_provider: Optional[Callable[[], Sequence[Point2]]] = None,
    ):
        super().__init__()
        self.addon_type = addon_type
        self.parent_type = parent_type
        self.to_count = to_count
        self.slots_provider = slots_provider

    async def execute(self) -> bool:
        target_count = self._target_count()
        if self.get_count(self.addon_type, include_pending=False, include_not_ready=True) >= target_count:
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

    def _target_count(self) -> int:
        if callable(self.to_count):
            return self.to_count()
        return self.to_count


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


class WorkerRoleWatchdog(ActBase):
    async def execute(self) -> bool:
        builders = self.roles.units(UnitTask.Building).of_type({UnitTypeId.SCV})
        for worker in builders:
            if not should_release_builder(worker.is_constructing_scv, bool(worker.orders)):
                continue
            self.roles.clear_task(worker)
            mineral_fields = self.ai.mineral_field.closer_than(15, worker.position)
            if mineral_fields.exists:
                worker.gather(mineral_fields.closest_to(worker))
        return True


class AdaptiveMidgameScout(ActBase):
    def __init__(self, state_provider: Callable[[], AdaptiveResponseState], interval: int = 40):
        super().__init__()
        self.state_provider = state_provider
        self.interval = interval
        self.scout_tag: Optional[int] = None
        self.last_command = 0.0

    async def execute(self) -> bool:
        state = self.state_provider()
        if state.phase == TerranPhase.OPENING or state.combat_posture == CombatPosture.HOLD_WALL:
            self._release_scout()
            return True

        target = self._target(state.scout_directive)
        if target is None:
            self._release_scout()
            return True

        scout = self._current_scout()
        if scout is None:
            scout = self._select_scout(target, state)
        if scout is None:
            return True

        self.roles.set_task(UnitTask.Scouting, scout)
        self.roles.refresh_task(scout)
        self.scout_tag = scout.tag

        command_interval = 8 if state.need_midgame_scout else self.interval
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
        candidate_groups = [
            self.roles.free_units.of_type({UnitTypeId.REAPER}),
            self.roles.free_units.of_type({UnitTypeId.HELLION, UnitTypeId.CYCLONE}),
            self.roles.free_units.of_type({UnitTypeId.BANSHEE}),
            self.roles.free_units.of_type({UnitTypeId.VIKINGFIGHTER}),
            self.roles.free_units.of_type({UnitTypeId.MARINE}),
        ]
        for candidates in candidate_groups:
            if is_bio_style_build(state.active_build) and candidates.of_type({UnitTypeId.MARINE}).amount > 0 and self.cache.own(UnitTypeId.MARINE).amount <= 24:
                continue
            if state.active_build == TerranBuildId.MECH and candidates.of_type({UnitTypeId.HELLION}).amount > 0 and self.cache.own(UnitTypeId.HELLION).amount <= 4:
                continue
            if candidates.exists:
                return candidates.closest_to(target)
        return None

    def _target(self, directive: ScoutDirective) -> Optional[Point2]:
        state = self.state_provider()
        if _drop_refresh_requested(state):
            return _drop_target_point(self.zone_manager, self.ai.time, state.drop_target)
        if directive == ScoutDirective.NATURAL_CHECK:
            return _enemy_zone_center_target(self.zone_manager, 1)
        if directive == ScoutDirective.THIRD_CHECK:
            return _enemy_zone_center_target(self.zone_manager, 2)
        if directive == ScoutDirective.TECH_PATH_CHECK:
            return _enemy_zone_mineral_target(self.zone_manager, 0)
        if directive == ScoutDirective.HIDDEN_BASE_CHECK:
            return self._hidden_base_target()
        if directive == ScoutDirective.OPENING_REAPER:
            return _enemy_zone_center_target(self.zone_manager, 0)
        return None

    def _zone_target(self, index: int, towards_minerals: bool = False) -> Optional[Point2]:
        if towards_minerals:
            return _enemy_zone_mineral_target(self.zone_manager, index)
        return _enemy_zone_center_target(self.zone_manager, index)

    def _hidden_base_target(self) -> Optional[Point2]:
        best_zone = None
        best_score = -1.0
        for zone in self.zone_manager.enemy_expansion_zones[3:]:
            last_seen = max(zone.last_scouted_center, zone.last_scouted_mineral_line)
            score = self.ai.time - last_seen
            if zone.is_enemys:
                score += 30
            if score > best_score:
                best_score = score
                best_zone = zone
        if best_zone is None:
            return self._zone_target(2)
        return best_zone.center_location.towards(best_zone.gather_point, 4)


class AdaptiveTvZHarass(ActBase):
    def __init__(self, state_provider: Callable[[], AdaptiveResponseState], interval: int = 6):
        super().__init__()
        self.state_provider = state_provider
        self.interval = interval
        self.harass_tags: set[int] = set()
        self.last_command = 0.0

    async def execute(self) -> bool:
        state = self.state_provider()
        if state.opening_build != TerranBuildId.HELLION_BANSHEE or self.ai.enemy_race != Race.Zerg:
            self._release_all()
            return True

        directive = state.harass_directive
        if directive == HarassDirective.NONE:
            self._release_all()
            return True

        units = self._select_units(state)
        if not units:
            self._release_all()
            return True

        active_tags = set()
        for unit in units:
            active_tags.add(unit.tag)
            self.roles.set_task(UnitTask.Reserved, unit)
            self.roles.refresh_task(unit)
            target = self._target_for_unit(unit, directive, state)
            if target is None:
                continue
            if self.ai.time <= self.last_command + self.interval and unit.distance_to(target) < 10:
                continue
            self._issue_order(unit, target, directive, state)

        self.last_command = self.ai.time
        self._release_missing(active_tags)
        return True

    def _select_units(self, state: AdaptiveResponseState) -> list[Unit]:
        hellions = self._units_for_harass({UnitTypeId.HELLION}, 4)
        banshees = self._units_for_harass({UnitTypeId.BANSHEE}, 2)

        if state.harass_directive == HarassDirective.RETREAT_HOME:
            return hellions + banshees

        selected = banshees
        if state.harass_directive in {HarassDirective.DENY_THIRD, HarassDirective.CLEAR_OVERLORDS}:
            selected = hellions + banshees
        elif state.harass_directive == HarassDirective.PICK_OFF_DRONES:
            selected = banshees + hellions[:2]
        return selected

    def _units_for_harass(self, unit_types: set[UnitTypeId], limit: int) -> list[Unit]:
        reserved = [unit for unit in self.roles.units(UnitTask.Reserved).of_type(unit_types) if unit.tag in self.harass_tags]
        free_units = list(self.roles.free_units.of_type(unit_types))
        selected = reserved[:limit]
        seen = {unit.tag for unit in selected}
        for unit in free_units:
            if unit.tag in seen:
                continue
            selected.append(unit)
            seen.add(unit.tag)
            if len(selected) >= limit:
                break
        return selected

    def _issue_order(
        self,
        unit: Unit,
        target: Point2,
        directive: HarassDirective,
        state: AdaptiveResponseState,
    ):
        if directive == HarassDirective.RETREAT_HOME:
            unit.move(target)
            return

        if unit.type_id == UnitTypeId.BANSHEE and state.scout_directive == ScoutDirective.TECH_PATH_CHECK:
            unit.move(target)
            return

        if directive == HarassDirective.PICK_OFF_DRONES:
            workers = self.cache.enemy(UnitTypeId.DRONE).closer_than(10, unit)
            if workers.exists:
                unit.attack(workers.closest_to(unit))
                return

        if directive == HarassDirective.CLEAR_OVERLORDS:
            overlords = self.cache.enemy({UnitTypeId.OVERLORD, UnitTypeId.OVERSEER}).closer_than(11, unit)
            if overlords.exists:
                unit.attack(overlords.closest_to(unit))
                return

        if directive == HarassDirective.DENY_THIRD and unit.type_id == UnitTypeId.HELLION:
            workers = self.cache.enemy(UnitTypeId.DRONE).closer_than(12, target)
            if workers.exists:
                unit.attack(workers.closest_to(unit))
                return

        unit.attack(target)

    def _target_for_unit(
        self,
        unit: Unit,
        directive: HarassDirective,
        state: AdaptiveResponseState,
    ) -> Optional[Point2]:
        if directive == HarassDirective.RETREAT_HOME:
            if len(self.zone_manager.our_zones) > 1:
                natural = self.zone_manager.our_zones[1]
                return natural.center_location.towards(natural.gather_point, 3)
            return self.zone_manager.our_zones[0].center_location

        if unit.type_id == UnitTypeId.BANSHEE and state.scout_directive == ScoutDirective.TECH_PATH_CHECK:
            return self._zone_mineral_target(0)

        if directive == HarassDirective.DENY_THIRD:
            return self._zone_mineral_target(2) or self._zone_center_target(1)
        if directive == HarassDirective.PICK_OFF_DRONES:
            return self._zone_mineral_target(1) or self._zone_mineral_target(0)
        if directive == HarassDirective.CLEAR_OVERLORDS:
            return self._zone_center_target(0)
        return None

    def _zone_center_target(self, index: int) -> Optional[Point2]:
        if index >= len(self.zone_manager.enemy_expansion_zones):
            return None
        zone = self.zone_manager.enemy_expansion_zones[index]
        return zone.center_location.towards(zone.gather_point, 3)

    def _zone_mineral_target(self, index: int) -> Optional[Point2]:
        if index >= len(self.zone_manager.enemy_expansion_zones):
            return None
        zone = self.zone_manager.enemy_expansion_zones[index]
        return zone.center_location.towards(zone.behind_mineral_position_center, 3)

    def _release_all(self):
        self._release_missing(set())

    def _release_missing(self, active_tags: set[int]):
        for tag in set(self.harass_tags):
            if tag in active_tags:
                continue
            self.roles.clear_task(tag)
            self.harass_tags.discard(tag)
        for tag in active_tags:
            self.harass_tags.add(tag)


class AdaptiveMedivacSupport(ActBase):
    def __init__(
        self,
        state_provider: Callable[[], AdaptiveResponseState],
        interval: float = 1.25,
        detach_distance: float = 12.0,
        min_cluster_size: int = 8,
    ):
        super().__init__()
        self.state_provider = state_provider
        self.interval = interval
        self.detach_distance = detach_distance
        self.min_cluster_size = min_cluster_size
        self.last_command = 0.0

    async def execute(self) -> bool:
        medivacs = list(self.cache.own(UnitTypeId.MEDIVAC).ready)
        if not medivacs:
            return True

        reserved_medivacs = {unit.tag for unit in self.roles.units(UnitTask.Reserved).of_type({UnitTypeId.MEDIVAC})}
        for medivac in medivacs:
            if medivac.tag in reserved_medivacs:
                continue
            if self.roles.unit_role(medivac) == UnitTask.Defending:
                self.roles.clear_task(medivac)

        state = self.state_provider()
        if not is_bio_style_build(state.active_build):
            return True

        cluster = _largest_unit_cluster(self.cache.own(BIO_SUPPORT_TYPES))
        if len(cluster) < self.min_cluster_size:
            return True

        cluster_center = _cluster_center(cluster)
        if cluster_center is None:
            return True

        rejoin_point = cluster_center
        if self.ai.start_location is not None:
            rejoin_point = cluster_center.towards(self.ai.start_location, 2)

        should_command = self.ai.time > self.last_command + self.interval
        for medivac in medivacs:
            if medivac.tag in reserved_medivacs:
                continue

            nearest_cluster_distance = min(medivac.distance_to(unit) for unit in cluster)
            if nearest_cluster_distance <= self.detach_distance:
                continue

            self.roles.clear_task(medivac)
            if should_command:
                medivac.move(rejoin_point)

        if should_command:
            self.last_command = self.ai.time
        return True


class AdaptiveAirEscort(ActBase):
    def __init__(
        self,
        state_provider: Callable[[], AdaptiveResponseState],
        interval: float = 1.0,
        detach_distance: float = 14.0,
        min_cluster_size: int = 8,
    ):
        super().__init__()
        self.state_provider = state_provider
        self.interval = interval
        self.detach_distance = detach_distance
        self.min_cluster_size = min_cluster_size
        self.last_command = 0.0

    async def execute(self) -> bool:
        state = self.state_provider()
        if not is_bio_style_build(state.active_build):
            return True

        if not (
            state.need_anti_air
            or state.need_detection
            or state.tvp_plan in {TvPPlan.DARK_TEMPLAR, TvPPlan.SKYTOSS_PIVOT}
        ):
            return True

        air_units = list(self.cache.own(AIR_ESCORT_TYPES).ready)
        if not air_units:
            return True

        reserved_tags = {unit.tag for unit in self.roles.units(UnitTask.Reserved).of_type(AIR_ESCORT_TYPES)}
        scouting_tags = {unit.tag for unit in self.roles.units(UnitTask.Scouting).of_type(AIR_ESCORT_TYPES)}
        for air_unit in air_units:
            if air_unit.tag in reserved_tags or air_unit.tag in scouting_tags:
                continue
            if self.roles.unit_role(air_unit) == UnitTask.Defending:
                self.roles.clear_task(air_unit)

        cluster = _largest_unit_cluster(self.cache.own(BIO_SUPPORT_TYPES))
        if len(cluster) < self.min_cluster_size:
            return True

        cluster_center = _cluster_center(cluster)
        if cluster_center is None:
            return True

        escort_point = cluster_center
        if self.ai.start_location is not None:
            escort_point = cluster_center.towards(self.ai.start_location, 3)

        should_command = self.ai.time > self.last_command + self.interval
        for air_unit in air_units:
            if air_unit.tag in reserved_tags or air_unit.tag in scouting_tags:
                continue

            nearest_cluster_distance = min(air_unit.distance_to(unit) for unit in cluster)
            if nearest_cluster_distance <= self.detach_distance:
                continue

            self.roles.clear_task(air_unit)
            if should_command:
                offset = Point2((((air_unit.tag % 5) - 2) * 0.8, ((air_unit.tag % 7) - 3) * 0.6))
                air_unit.move(escort_point.offset(offset))

        if should_command:
            self.last_command = self.ai.time
        return True


class AdaptiveMineNetwork(ActBase):
    def __init__(self, layout: TerranLayoutManager, state_provider: Callable[[], AdaptiveResponseState], interval: float = 0.9):
        super().__init__()
        self.layout = layout
        self.state_provider = state_provider
        self.interval = interval
        self.assigned_tags: set[int] = set()
        self.last_command = 0.0

    async def execute(self) -> bool:
        state = self.state_provider()
        mines = list(self.cache.own(MINE_TYPES).ready)
        if not mines:
            self._release_missing(set())
            return True

        if not is_bio_style_build(state.active_build) and state.production_demand.widow_mine_target <= 0:
            self._release_missing(set())
            return True

        anchors = self._defensive_anchors(state) + self._vision_anchors(state)
        if not anchors:
            self._release_missing(set())
            return True

        assignments = self._assign_mines(mines, anchors)
        active_tags: set[int] = set()
        should_command = self.ai.time > self.last_command + self.interval
        for mine, anchor in assignments:
            active_tags.add(mine.tag)
            self.roles.set_task(UnitTask.Reserved, mine)
            self.roles.refresh_task(mine)
            if should_command:
                self._command_mine(mine, anchor)

        if should_command:
            self.last_command = self.ai.time
        self._release_missing(active_tags)
        return True

    def _assign_mines(self, mines: Sequence[Unit], anchors: Sequence[Point2]) -> list[Tuple[Unit, Point2]]:
        assigned: list[Tuple[Unit, Point2]] = []
        used_tags: set[int] = set()
        for anchor in anchors:
            candidates = [mine for mine in mines if mine.tag not in used_tags]
            if not candidates:
                break
            mine = min(
                candidates,
                key=lambda unit: (unit.tag not in self.assigned_tags, unit.distance_to(anchor)),
            )
            assigned.append((mine, anchor))
            used_tags.add(mine.tag)
        return assigned

    def _defensive_anchors(self, state: AdaptiveResponseState) -> list[Point2]:
        target_count = state.production_demand.defensive_mine_target
        if target_count <= 0:
            return []
        anchors: list[Point2] = []
        if self.layout.ready and self.layout.profile is not None:
            anchors.extend(self.layout.profile.defensive_mine_positions[:target_count])
        if anchors:
            return list(_unique_positions(anchors))[:target_count]

        if len(self.zone_manager.our_zones) > 1:
            natural = self.zone_manager.our_zones[1]
            anchors.append(natural.center_location.towards(natural.gather_point, 3))
        if self.zone_manager.our_zones:
            main = self.zone_manager.our_zones[0]
            anchors.append(main.behind_mineral_position_center.towards(main.center_location, 3))
        if len(self.zone_manager.our_zones) > 2:
            third = self.zone_manager.our_zones[2]
            anchors.append(third.center_location.towards(third.gather_point, 3))
        return list(_unique_positions(anchors))[:target_count]

    def _vision_anchors(self, state: AdaptiveResponseState) -> list[Point2]:
        target_count = state.production_demand.vision_mine_target
        if target_count <= 0:
            return []

        anchors: list[Point2] = []
        anchors.extend([tower.position for tower in self.ai.watchtowers])

        if len(self.zone_manager.our_zones) > 1 and len(self.zone_manager.enemy_expansion_zones) > 1:
            natural = self.zone_manager.our_zones[1]
            enemy_natural = self.zone_manager.enemy_expansion_zones[1]
            anchors.append(
                natural.center_location.towards(
                    enemy_natural.center_location,
                    min(18, natural.center_location.distance_to(enemy_natural.center_location) * 0.45),
                )
            )

        anchors.append(self.ai.game_info.map_center)

        if len(self.zone_manager.enemy_expansion_zones) > 2:
            enemy_third = self.zone_manager.enemy_expansion_zones[2]
            anchors.append(enemy_third.center_location.towards(enemy_third.gather_point, 4))

        outer_zone = _outer_enemy_zone(self.zone_manager, self.ai.time)
        if outer_zone is not None:
            anchors.append(outer_zone.center_location.towards(outer_zone.gather_point, 4))

        return list(_unique_positions(anchors))[:target_count]

    def _command_mine(self, mine: Unit, anchor: Point2):
        if mine.type_id == UnitTypeId.WIDOWMINEBURROWED and mine.distance_to(anchor) > 2.5:
            mine(AbilityId.BURROWUP_WIDOWMINE)
            return
        if mine.distance_to(anchor) > 1.25:
            mine.move(anchor)
            return
        if mine.type_id == UnitTypeId.WIDOWMINE:
            mine(AbilityId.BURROWDOWN_WIDOWMINE)

    def _release_missing(self, active_tags: set[int]):
        for tag in set(self.assigned_tags):
            if tag in active_tags:
                continue
            self.roles.clear_task(tag)
            self.assigned_tags.discard(tag)
        self.assigned_tags.update(active_tags)


class AdaptiveBioDrop(ActBase):
    def __init__(self, intel, state_provider: Callable[[], AdaptiveResponseState], interval: float = 1.5):
        super().__init__()
        self.intel = intel
        self.state_provider = state_provider
        self.interval = interval
        self.medivac_tag: Optional[int] = None
        self.marine_tags: set[int] = set()
        self.last_command = 0.0
        self.harass_started_at = 0.0

    async def execute(self) -> bool:
        state = self.state_provider()
        mission = self.intel.get_drop_mission()
        if mission.phase == DropPhase.NONE and mission.directive == DropDirective.NONE:
            self._release_all()
            return True

        release_point = _natural_release_point(self.zone_manager)
        if release_point is None:
            self._release_all()
            self.intel.set_drop_mission(replace(mission, phase=DropPhase.NONE, directive=DropDirective.NONE))
            return True

        target_point = _drop_target_point(self.zone_manager, self.ai.time, mission.target)
        load_point = release_point
        if target_point is None and mission.phase in {
            DropPhase.STAGE,
            DropPhase.LOAD,
            DropPhase.LAUNCH,
            DropPhase.UNLOAD,
            DropPhase.HARASS,
        }:
            mission = self._start_return(mission, "Lost drop target")
            target_point = release_point
        elif target_point is None:
            target_point = release_point
        stage_point = _stage_point(self.ai, load_point, target_point)

        medivac = self._select_medivac(load_point)
        marines = self._select_marines(load_point, mission.cargo_size or DROP_MARINE_COUNT, medivac)
        mission = replace(mission, cargo_size=self._cargo_size(medivac))

        if mission.directive == DropDirective.RECALL:
            mission = self._start_return(mission, mission.status)

        if medivac is None and mission.phase in {
            DropPhase.STAGE,
            DropPhase.LOAD,
            DropPhase.LAUNCH,
            DropPhase.UNLOAD,
            DropPhase.HARASS,
            DropPhase.PICKUP,
            DropPhase.RETURN,
        }:
            self._release_all()
            self.intel.set_drop_mission(self._complete_cycle(mission, "Drop medivac lost"))
            return True

        if mission.phase == DropPhase.STAGE:
            mission = self._phase_stage(mission, medivac, marines, load_point)
        elif mission.phase == DropPhase.LOAD:
            mission = self._phase_load(mission, medivac, marines, load_point)
        elif mission.phase == DropPhase.LAUNCH:
            mission = self._phase_launch(mission, medivac, target_point, stage_point, state)
        elif mission.phase == DropPhase.UNLOAD:
            mission = self._phase_unload(mission, medivac, marines, target_point, state)
        elif mission.phase == DropPhase.HARASS:
            mission = self._phase_harass(mission, medivac, marines, target_point, state)
        elif mission.phase == DropPhase.PICKUP:
            mission = self._phase_pickup(mission, medivac, marines, release_point)
        elif mission.phase == DropPhase.RETURN:
            mission = self._phase_return(mission, medivac, release_point)
        elif mission.phase == DropPhase.RELEASE:
            mission = self._phase_release(mission, medivac, release_point)

        self.intel.set_drop_mission(mission)
        return True

    def _phase_stage(self, mission: DropMission, medivac: Optional[Unit], marines: list[Unit], load_point: Point2) -> DropMission:
        if medivac is None or len(marines) < DROP_MARINE_COUNT:
            return replace(mission, status="Waiting for 1 medivac and 8 marines", cargo_size=len(marines))

        self._reserve_package(medivac, marines)
        if self.ai.time > self.last_command + self.interval:
            medivac.move(load_point)
            for marine in marines:
                marine.move(load_point)
            self.last_command = self.ai.time

        ready_marines = [marine for marine in marines if marine.distance_to(load_point) < 6]
        if medivac.distance_to(load_point) < 6 and len(ready_marines) >= 6:
            return replace(
                mission,
                directive=DropDirective.CONTINUE,
                phase=DropPhase.LOAD,
                status="Load 8 marines",
                cargo_size=DROP_MARINE_COUNT,
            )
        return replace(mission, directive=DropDirective.CONTINUE, status="Stage drop package", cargo_size=DROP_MARINE_COUNT)

    def _phase_load(self, mission: DropMission, medivac: Optional[Unit], marines: list[Unit], load_point: Point2) -> DropMission:
        if medivac is None:
            return self._complete_cycle(mission, "Drop medivac lost during load")

        self._reserve_package(medivac, marines)
        if self.ai.time > self.last_command + self.interval:
            medivac.move(load_point)
            for marine in marines:
                if marine.distance_to(medivac) > 3:
                    marine.move(medivac.position)
                else:
                    medivac(AbilityId.LOAD_MEDIVAC, marine)
            self.last_command = self.ai.time

        cargo_size = self._cargo_size(medivac)
        if cargo_size >= DROP_MARINE_COUNT:
            return replace(mission, directive=DropDirective.CONTINUE, phase=DropPhase.LAUNCH, status="Launch drop", cargo_size=cargo_size)
        return replace(
            mission,
            directive=DropDirective.CONTINUE,
            status=f"Loading marines {cargo_size}/{DROP_MARINE_COUNT}",
            cargo_size=cargo_size,
        )

    def _phase_launch(
        self,
        mission: DropMission,
        medivac: Optional[Unit],
        target_point: Point2,
        stage_point: Point2,
        state: AdaptiveResponseState,
    ) -> DropMission:
        if medivac is None:
            return self._complete_cycle(mission, "Drop medivac lost on launch")
        if self._should_abort_drop(mission, medivac, target_point, state):
            return self._start_return(mission, "Abort launch and return home")

        launch_target = stage_point if medivac.distance_to(stage_point) > 6 else target_point
        if self.ai.time > self.last_command + self.interval:
            medivac.move(launch_target)
            self.last_command = self.ai.time

        if medivac.distance_to(target_point) < 8:
            return replace(mission, directive=DropDirective.CONTINUE, phase=DropPhase.UNLOAD, status="Unload behind mineral line", cargo_size=self._cargo_size(medivac))
        return replace(mission, directive=DropDirective.CONTINUE, status="Launching drop along map edge", cargo_size=self._cargo_size(medivac))

    def _phase_unload(
        self,
        mission: DropMission,
        medivac: Optional[Unit],
        marines: list[Unit],
        target_point: Point2,
        state: AdaptiveResponseState,
    ) -> DropMission:
        if medivac is None:
            return self._complete_cycle(mission, "Drop medivac lost before unload")
        if self._should_abort_drop(mission, medivac, target_point, state):
            return self._start_return(mission, "Abort unload and return home")

        if self.ai.time > self.last_command + self.interval:
            medivac(AbilityId.UNLOADALLAT_MEDIVAC, target_point)
            self.last_command = self.ai.time

        if not medivac.has_cargo:
            self.harass_started_at = self.ai.time
            visible_marines = len([marine for marine in marines if marine.distance_to(target_point) < 10])
            cargo_size = min(DROP_MARINE_COUNT, max(visible_marines, len(marines)))
            return replace(mission, directive=DropDirective.CONTINUE, phase=DropPhase.HARASS, status="Harass mineral line", cargo_size=cargo_size)
        return replace(mission, directive=DropDirective.CONTINUE, status="Unloading marine drop", cargo_size=self._cargo_size(medivac))

    def _phase_harass(
        self,
        mission: DropMission,
        medivac: Optional[Unit],
        marines: list[Unit],
        target_point: Point2,
        state: AdaptiveResponseState,
    ) -> DropMission:
        if medivac is None:
            return self._complete_cycle(mission, "Drop medivac lost during harass")
        cargo_size = min(DROP_MARINE_COUNT, max(len(marines), self._cargo_size(medivac)))
        if self._should_abort_drop(mission, medivac, target_point, state) or cargo_size <= 3 or self.ai.time > self.harass_started_at + 14:
            return self._start_return(mission, "Pickup drop and return")

        self._reserve_package(medivac, marines)
        harass_target = self._harass_target(target_point, marines)
        if self.ai.time > self.last_command + self.interval:
            if harass_target is None:
                for marine in marines:
                    marine.attack(target_point)
            else:
                for marine in marines:
                    marine.attack(harass_target)
            medivac.move(target_point.towards(medivac.position, 2))
            self.last_command = self.ai.time
        return replace(mission, directive=DropDirective.CONTINUE, status="Harassing worker line", cargo_size=cargo_size)

    def _phase_pickup(
        self,
        mission: DropMission,
        medivac: Optional[Unit],
        marines: list[Unit],
        release_point: Point2,
    ) -> DropMission:
        if medivac is None:
            self._release_all()
            return self._complete_cycle(mission, "Drop medivac lost during pickup")

        self._reserve_package(medivac, marines)
        if marines:
            pickup_anchor = medivac.position.towards(marines[0].position, min(3, medivac.distance_to(marines[0])))
        else:
            pickup_anchor = release_point
        if self.ai.time > self.last_command + self.interval:
            medivac.move(pickup_anchor)
            for marine in marines:
                if marine.distance_to(medivac) > 3:
                    marine.move(medivac.position)
                else:
                    medivac(AbilityId.LOAD_MEDIVAC, marine)
            self.last_command = self.ai.time

        if not marines or (self._cargo_size(medivac) > 0 and len(marines) <= 3):
            return replace(mission, directive=DropDirective.CONTINUE, phase=DropPhase.RETURN, status="Return drop home", cargo_size=self._cargo_size(medivac))
        return replace(mission, directive=DropDirective.CONTINUE, status="Picking up marines", cargo_size=max(len(marines), self._cargo_size(medivac)))

    def _phase_return(self, mission: DropMission, medivac: Optional[Unit], release_point: Point2) -> DropMission:
        if medivac is None:
            self._release_all()
            return self._complete_cycle(mission, "Drop returned on foot")
        if self.ai.time > self.last_command + self.interval:
            medivac.move(release_point)
            self.last_command = self.ai.time
        if medivac.distance_to(release_point) < 7:
            return replace(mission, directive=DropDirective.CONTINUE, phase=DropPhase.RELEASE, status="Release drop package", cargo_size=self._cargo_size(medivac))
        return replace(mission, directive=DropDirective.CONTINUE, status="Returning drop home", cargo_size=self._cargo_size(medivac))

    def _phase_release(self, mission: DropMission, medivac: Optional[Unit], release_point: Point2) -> DropMission:
        if medivac is not None and medivac.has_cargo and self.ai.time > self.last_command + self.interval:
            medivac(AbilityId.UNLOADALLAT_MEDIVAC, release_point)
            self.last_command = self.ai.time
            return replace(mission, directive=DropDirective.CONTINUE, status="Unloading return cargo", cargo_size=self._cargo_size(medivac))

        for marine in self._assigned_marines(None):
            marine.move(release_point)
        self._release_all()
        return self._complete_cycle(mission, "Drop cycle complete")

    def _reserve_package(self, medivac: Unit, marines: list[Unit]):
        self.roles.set_task(UnitTask.Reserved, medivac)
        self.roles.refresh_task(medivac)
        self.medivac_tag = medivac.tag
        for marine in marines:
            self.roles.set_task(UnitTask.Reserved, marine)
            self.roles.refresh_task(marine)
            self.marine_tags.add(marine.tag)

    def _select_medivac(self, load_point: Point2) -> Optional[Unit]:
        if self.medivac_tag is not None:
            medivac = self.cache.by_tag(self.medivac_tag)
            if medivac is not None and medivac.type_id == UnitTypeId.MEDIVAC and medivac.is_ready:
                return medivac
            self.medivac_tag = None

        reserved = list(self.roles.units(UnitTask.Reserved).of_type({UnitTypeId.MEDIVAC}).ready)
        free_units = list(self.roles.free_units.of_type({UnitTypeId.MEDIVAC}).ready)
        candidates = reserved + [unit for unit in free_units if unit.tag not in {med.tag for med in reserved}]
        if not candidates:
            return None
        medivac = min(candidates, key=lambda unit: unit.distance_to(load_point))
        self.medivac_tag = medivac.tag
        return medivac

    def _select_marines(self, load_point: Point2, target_count: int, medivac: Optional[Unit]) -> list[Unit]:
        target_count = min(target_count, DROP_MARINE_COUNT)
        marines = self._assigned_marines(medivac)
        seen = {marine.tag for marine in marines}
        free_units = list(self.roles.free_units.of_type({UnitTypeId.MARINE}))
        for marine in sorted(free_units, key=lambda unit: unit.distance_to(load_point)):
            if marine.tag in seen:
                continue
            marines.append(marine)
            seen.add(marine.tag)
            self.marine_tags.add(marine.tag)
            if len(marines) >= target_count:
                return marines[:target_count]
        return marines[:target_count]

    def _assigned_marines(self, medivac: Optional[Unit]) -> list[Unit]:
        passenger_tags = medivac.passengers_tags if medivac is not None else set()
        active_tags = set()
        marines: list[Unit] = []
        for tag in sorted(set(self.marine_tags))[:DROP_MARINE_COUNT]:
            unit = self.cache.by_tag(tag)
            if unit is not None and unit.type_id == UnitTypeId.MARINE:
                marines.append(unit)
                active_tags.add(tag)
            elif tag in passenger_tags:
                active_tags.add(tag)
        self.marine_tags = set(sorted(active_tags | passenger_tags)[:DROP_MARINE_COUNT])
        return marines

    def _cargo_size(self, medivac: Optional[Unit]) -> int:
        cargo = medivac.cargo_used if medivac is not None else 0
        assigned_visible = len(self._assigned_marines(medivac))
        return min(DROP_MARINE_COUNT, max(cargo, assigned_visible))

    def _should_abort_drop(
        self,
        mission: DropMission,
        medivac: Unit,
        target_point: Point2,
        state: AdaptiveResponseState,
    ) -> bool:
        if state.threat_state == ThreatState.EMERGENCY or state.combat_posture in {CombatPosture.HOLD_WALL, CombatPosture.RETREAT}:
            return True
        if medivac.health_percentage < 0.5:
            return True
        if self.cache.enemy({UnitTypeId.MUTALISK}).closer_than(13, medivac).exists:
            return True
        if self._has_hard_anti_air(target_point):
            return True
        return mission.cargo_size <= 3 and mission.phase in {DropPhase.HARASS, DropPhase.PICKUP}

    def _has_hard_anti_air(self, point: Point2) -> bool:
        if self.cache.enemy(DROP_HARD_AA_TYPES).closer_than(11, point).exists:
            return True
        queens = self.cache.enemy({UnitTypeId.QUEEN}).closer_than(10, point)
        return queens.amount >= 3

    def _harass_target(self, target_point: Point2, marines: list[Unit]):
        workers = self.cache.enemy(UnitTypeId.DRONE).closer_than(12, target_point)
        if workers.exists:
            return workers.closest_to(target_point)

        tech_structures = self.cache.enemy_structures.closer_than(12, target_point).exclude_type(ZERG_TOWNHALLS | {UnitTypeId.SPORECRAWLER})
        if tech_structures.exists:
            unfinished = tech_structures.filter(lambda unit: not unit.is_ready)
            return unfinished.closest_to(target_point) if unfinished.exists else tech_structures.closest_to(target_point)

        queens = self.cache.enemy({UnitTypeId.QUEEN}).closer_than(12, target_point)
        if queens.amount == 1:
            return queens.first

        townhalls = self.cache.enemy(ZERG_TOWNHALLS).closer_than(15, target_point)
        if townhalls.exists:
            return townhalls.closest_to(target_point)
        return None

    def _start_return(self, mission: DropMission, status: str) -> DropMission:
        phase = DropPhase.PICKUP if self.marine_tags else DropPhase.RETURN
        return replace(
            mission,
            directive=DropDirective.CONTINUE,
            phase=phase,
            status=status,
            cooldown_until=max(mission.cooldown_until, self.ai.time + 45),
        )

    def _complete_cycle(self, mission: DropMission, status: str) -> DropMission:
        return replace(
            mission,
            directive=DropDirective.NONE,
            phase=DropPhase.NONE,
            status=status,
            cooldown_until=max(mission.cooldown_until, self.ai.time + 45),
            cargo_size=0,
        )

    def _release_all(self):
        if self.medivac_tag is not None:
            self.roles.clear_task(self.medivac_tag)
            self.medivac_tag = None
        for tag in set(self.marine_tags):
            self.roles.clear_task(tag)
        self.marine_tags.clear()


class AdaptiveStarportQueueControl(ActBase):
    def __init__(self, medivac_allowed_provider: Callable[[], bool]):
        super().__init__()
        self.medivac_allowed_provider = medivac_allowed_provider

    async def execute(self) -> bool:
        if self.medivac_allowed_provider():
            return True

        medivac_ability = self.ai._game_data.units[UnitTypeId.MEDIVAC.value].creation_ability
        for starport in self.cache.own(UnitTypeId.STARPORT).ready:
            if not starport.orders:
                continue
            if any(self._is_medivac_order(order, medivac_ability) for order in starport.orders):
                starport(AbilityId.CANCEL)
        return True

    @staticmethod
    def _is_medivac_order(order, medivac_ability) -> bool:
        ability_id = getattr(order.ability, "id", None)
        exact_id = getattr(order.ability, "exact_id", None)
        id_name = getattr(ability_id, "name", "")
        exact_name = getattr(exact_id, "name", "")
        return (
            ability_id == medivac_ability.id
            or exact_id == getattr(medivac_ability, "exact_id", None)
            or "MEDIVAC" in id_name
            or "MEDIVAC" in exact_name
        )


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
            if self._scan_enemy(orbitals, state):
                return True

        if state.need_midgame_scout and self.ai.time > self.last_scan + 30:
            if self._scan_enemy(orbitals, state):
                return True

        if state.phase != TerranPhase.OPENING and self.ai.time > self.last_scan + self.scan_interval:
            self._scan_enemy(orbitals, state)

        energy_bank = 50 if state.bank_scans else 0
        for orbital in orbitals:
            if orbital.energy < energy_bank + 50:
                continue
            mule_target = self._mule_target()
            if mule_target is not None:
                orbital(AbilityId.CALLDOWNMULE_CALLDOWNMULE, mule_target)
        return True

    def _scan_enemy(self, orbitals, state: AdaptiveResponseState) -> bool:
        scan_target = self._scan_target(state)
        if scan_target is None:
            return False
        for orbital in orbitals:
            if orbital.energy >= 50:
                orbital(AbilityId.SCANNERSWEEP_SCAN, scan_target)
                self.last_scan = self.ai.time
                return True
        return False

    def _scan_target(self, state: AdaptiveResponseState) -> Optional[Point2]:
        if _drop_refresh_requested(state):
            return _drop_target_point(self.zone_manager, self.ai.time, state.drop_target)
        if state.scout_directive == ScoutDirective.NATURAL_CHECK and len(self.zone_manager.enemy_expansion_zones) > 1:
            zone = self.zone_manager.enemy_expansion_zones[1]
            return zone.center_location
        if state.scout_directive == ScoutDirective.THIRD_CHECK and len(self.zone_manager.enemy_expansion_zones) > 2:
            zone = self.zone_manager.enemy_expansion_zones[2]
            return zone.center_location
        if state.scout_directive == ScoutDirective.TECH_PATH_CHECK and self.zone_manager.enemy_expansion_zones:
            zone = self.zone_manager.enemy_expansion_zones[0]
            return zone.center_location.towards(zone.behind_mineral_position_center, 3)
        if state.scout_directive == ScoutDirective.HIDDEN_BASE_CHECK:
            best_zone = None
            best_score = -1.0
            for zone in self.zone_manager.enemy_expansion_zones[3:]:
                score = self.ai.time - max(zone.last_scouted_center, zone.last_scouted_mineral_line)
                if score > best_score:
                    best_score = score
                    best_zone = zone
            if best_zone is not None:
                return best_zone.center_location

        if self.zone_manager.enemy_expansion_zones:
            return self.zone_manager.enemy_expansion_zones[0].center_location
        return None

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
