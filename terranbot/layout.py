from typing import Iterable, Optional, Sequence, Tuple

from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2
from sharpy.managers import ManagerBase
from sharpy.managers.core import BuildingSolver, ZoneManager

from terranbot.strategy import TerranLayoutProfile


def _unique_positions(points: Iterable[Point2]) -> Tuple[Point2, ...]:
    ordered = []
    for point in points:
        if point is None:
            continue
        if point not in ordered:
            ordered.append(point)
    return tuple(ordered)


def _filter_conflicting_positions(
    points: Sequence[Point2], blocked: Sequence[Point2], min_distance: float = 2.0
) -> Tuple[Point2, ...]:
    filtered = []
    for point in _unique_positions(points):
        if all(point.distance_to(other) >= min_distance for other in blocked):
            filtered.append(point)
    return tuple(filtered)


def partition_production_slots(
    production_slots: Sequence[Point2], barracks_count: int = 10, factory_count: int = 6
) -> Tuple[Tuple[Point2, ...], Tuple[Point2, ...], Tuple[Point2, ...]]:
    ordered = _unique_positions(production_slots)
    barracks_slots = []
    factory_slots = []
    starport_slots = []
    slot_cycle = ("barracks", "barracks", "factory", "starport")

    for index, slot in enumerate(ordered):
        bucket = slot_cycle[index % len(slot_cycle)]
        if bucket == "barracks" and len(barracks_slots) < barracks_count:
            barracks_slots.append(slot)
        elif bucket == "factory" and len(factory_slots) < factory_count:
            factory_slots.append(slot)
        elif bucket == "starport":
            starport_slots.append(slot)
        elif len(barracks_slots) < barracks_count:
            barracks_slots.append(slot)
        else:
            starport_slots.append(slot)

    return tuple(barracks_slots), tuple(factory_slots), tuple(starport_slots)


def build_layout_profile(
    buildings2x2: Sequence[Point2],
    buildings3x3: Sequence[Point2],
    wall2x2: Sequence[Point2],
    wall_barracks: Optional[Point2],
    bunker_positions: Sequence[Point2],
    turret_positions: Sequence[Point2],
    defensive_mine_positions: Sequence[Point2],
) -> TerranLayoutProfile:
    wall_depots = _unique_positions(wall2x2[:3])
    blocked_slots = set(wall2x2)
    if wall_barracks is not None:
        blocked_slots.add(wall_barracks)

    production_slots = [slot for slot in _unique_positions(buildings3x3) if slot not in blocked_slots]
    barracks_slots, factory_slots, starport_slots = partition_production_slots(production_slots)
    blocked_positions = list(wall_depots)
    if wall_barracks is not None:
        blocked_positions.append(wall_barracks)
    blocked_positions.extend(barracks_slots[:1])
    blocked_positions.extend(factory_slots[:1])
    blocked_positions.extend(starport_slots[:1])

    bunker_positions = _filter_conflicting_positions(bunker_positions, blocked_positions, min_distance=2.5)
    turret_positions = _filter_conflicting_positions(turret_positions, blocked_positions, min_distance=2.5)
    mine_blockers = tuple(blocked_positions) + bunker_positions + turret_positions
    defensive_mine_positions = _filter_conflicting_positions(defensive_mine_positions, mine_blockers, min_distance=2.25)

    profile = TerranLayoutProfile(
        wall_depots=wall_depots,
        wall_barracks=wall_barracks,
        barracks_slots=barracks_slots,
        factory_slots=factory_slots,
        starport_slots=starport_slots,
        bunker_positions=bunker_positions,
        turret_positions=turret_positions,
        defensive_mine_positions=defensive_mine_positions,
    )
    return validate_layout_profile(profile)


def validate_layout_profile(profile: TerranLayoutProfile) -> TerranLayoutProfile:
    errors = []
    blocked_positions = list(profile.wall_depots)
    if profile.wall_barracks is not None:
        blocked_positions.append(profile.wall_barracks)

    early_slots = []
    early_slots.extend(profile.barracks_slots[:1])
    early_slots.extend(profile.factory_slots[:1])
    early_slots.extend(profile.starport_slots[:1])
    blocked_positions.extend(early_slots)

    for anchor_name, anchors in (("bunker", profile.bunker_positions[:1]), ("turret", profile.turret_positions[:4])):
        for anchor in anchors:
            if any(anchor.distance_to(blocked) < 2.5 for blocked in blocked_positions):
                errors.append(f"{anchor_name}_anchor_conflict")
                break

    mine_blockers = blocked_positions + list(profile.bunker_positions[:1]) + list(profile.turret_positions[:4])
    for anchor in profile.defensive_mine_positions[:3]:
        if any(anchor.distance_to(blocked) < 2.25 for blocked in mine_blockers):
            errors.append("mine_anchor_conflict")
            break

    if profile.factory_slots and profile.starport_slots and profile.factory_slots[0].distance_to(profile.starport_slots[0]) < 2:
        errors.append("factory_starport_overlap")

    profile.reservation_errors = tuple(errors)
    return profile


class TerranLayoutManager(ManagerBase):
    building_solver: BuildingSolver
    zone_manager: ZoneManager

    def __init__(self):
        super().__init__()
        self.profile: Optional[TerranLayoutProfile] = None

    async def start(self, knowledge: "Knowledge"):
        await super().start(knowledge)
        self.building_solver = knowledge.get_required_manager(BuildingSolver)
        self.zone_manager = knowledge.get_required_manager(ZoneManager)

    async def update(self):
        if self.profile is not None:
            return
        if not self.building_solver.buildings3x3:
            return

        natural = self.zone_manager.expansion_zones[1]
        main = self.zone_manager.own_main_zone
        third = self.zone_manager.expansion_zones[2] if len(self.zone_manager.expansion_zones) > 2 else None

        wall_barracks = None
        if main.ramp and getattr(main.ramp, "ramp", None):
            wall_barracks = getattr(main.ramp.ramp, "barracks_in_middle", None)

        bunker_positions = [natural.center_location.towards(natural.gather_point, 5)]
        turret_positions = [
            main.behind_mineral_position_center,
            natural.behind_mineral_position_center,
            main.center_location.towards(main.behind_mineral_position_center, 4),
            natural.center_location.towards(natural.behind_mineral_position_center, 4),
            natural.center_location.towards(natural.gather_point, 4),
        ]
        defensive_mine_positions = [
            natural.center_location.towards(natural.gather_point, 2.5),
            main.behind_mineral_position_center.towards(main.center_location, 3.5),
        ]
        if third is not None:
            turret_positions.append(third.behind_mineral_position_center)
            defensive_mine_positions.append(third.center_location.towards(third.gather_point, 3))

        self.profile = build_layout_profile(
            self.building_solver.buildings2x2,
            self.building_solver.buildings3x3,
            self.building_solver.wall2x2,
            wall_barracks,
            bunker_positions,
            turret_positions,
            defensive_mine_positions,
        )

    async def post_update(self):
        return

    @property
    def ready(self) -> bool:
        return self.profile is not None

    def production_slots(self, unit_type: UnitTypeId) -> Tuple[Point2, ...]:
        if self.profile is None:
            return ()
        if unit_type == UnitTypeId.BARRACKS:
            return self.profile.barracks_slots
        if unit_type == UnitTypeId.FACTORY:
            return self.profile.factory_slots
        if unit_type == UnitTypeId.STARPORT:
            return self.profile.starport_slots
        return ()

    def bunker_anchor(self, index: int = 0) -> Optional[Point2]:
        if self.profile is None or index >= len(self.profile.bunker_positions):
            return None
        return self.profile.bunker_positions[index]

    def turret_anchor(self, index: int = 0) -> Optional[Point2]:
        if self.profile is None or index >= len(self.profile.turret_positions):
            return None
        return self.profile.turret_positions[index]
