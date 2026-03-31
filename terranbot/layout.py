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
) -> TerranLayoutProfile:
    wall_depots = _unique_positions(wall2x2[:3])
    blocked_slots = set(wall2x2)
    if wall_barracks is not None:
        blocked_slots.add(wall_barracks)

    production_slots = [slot for slot in _unique_positions(buildings3x3) if slot not in blocked_slots]
    barracks_slots, factory_slots, starport_slots = partition_production_slots(production_slots)

    return TerranLayoutProfile(
        wall_depots=wall_depots,
        wall_barracks=wall_barracks,
        barracks_slots=barracks_slots,
        factory_slots=factory_slots,
        starport_slots=starport_slots,
        bunker_positions=_unique_positions(bunker_positions),
        turret_positions=_unique_positions(turret_positions),
    )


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
        ]
        if third is not None:
            turret_positions.append(third.behind_mineral_position_center)

        self.profile = build_layout_profile(
            self.building_solver.buildings2x2,
            self.building_solver.buildings3x3,
            self.building_solver.wall2x2,
            wall_barracks,
            bunker_positions,
            turret_positions,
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
