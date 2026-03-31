from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple

from sc2.data import Race
from sc2.position import Point2


class TerranBuildId(Enum):
    TWO_ONE_ONE = "2-1-1"
    BIO = "bio"
    MECH = "mech"
    CC_FIRST = "cc_first"
    AIR = "air"


class TerranPhase(Enum):
    OPENING = "opening"
    TRANSITION_WINDOW = "transition_window"
    MIDGAME = "midgame"


class ThreatState(Enum):
    ECONOMIC = "economic"
    DEFENSIVE = "defensive"
    EMERGENCY = "emergency"


class TransitionDecision(Enum):
    NONE = "none"
    BIO = "bio"
    MECH = "mech"


@dataclass
class EnemyTechProfile:
    enemy_race: Optional[Race] = None
    worker_rush: bool = False
    proxy: bool = False
    one_base_all_in: bool = False
    fast_expand: bool = False
    fast_air: bool = False
    cloak_tech: bool = False
    greedy_third: bool = False
    ground_flood: bool = False
    early_pressure: bool = False
    tank_air_tvt: bool = False
    ling_bane_muta: bool = False
    unresolved_tech: bool = False
    enemy_expansions: int = 1
    enemy_gases: int = 0


@dataclass
class TerranLayoutProfile:
    wall_depots: Tuple[Point2, ...] = ()
    wall_barracks: Optional[Point2] = None
    barracks_slots: Tuple[Point2, ...] = ()
    factory_slots: Tuple[Point2, ...] = ()
    starport_slots: Tuple[Point2, ...] = ()
    bunker_positions: Tuple[Point2, ...] = ()
    turret_positions: Tuple[Point2, ...] = ()


@dataclass
class AdaptiveResponseState:
    opening_build: TerranBuildId
    active_build: TerranBuildId
    phase: TerranPhase
    threat_state: ThreatState
    transition_decision: TransitionDecision = TransitionDecision.NONE
    cancel_greed: bool = False
    hold_wall: bool = False
    need_detection: bool = False
    need_anti_air: bool = False
    take_fast_third: bool = False
    transition_to_bio: bool = False
    transition_to_mech: bool = False
    force_attack: bool = False
    need_midgame_scout: bool = False
    bank_scans: bool = False


BUILD_LABELS = {
    TerranBuildId.TWO_ONE_ONE: "2-1-1",
    TerranBuildId.BIO: "Bio",
    TerranBuildId.MECH: "Mech",
    TerranBuildId.CC_FIRST: "CC First",
    TerranBuildId.AIR: "1-1-1 Banshee",
}


def build_label(build_id: Optional[TerranBuildId]) -> str:
    if build_id is None:
        return "Unknown"
    return BUILD_LABELS.get(build_id, build_id.value)


def default_opening_for_race(enemy_race: Race) -> TerranBuildId:
    if enemy_race == Race.Zerg:
        return TerranBuildId.TWO_ONE_ONE
    return TerranBuildId.AIR


def phase_for_time(time_seconds: float) -> TerranPhase:
    if time_seconds < 4.5 * 60:
        return TerranPhase.OPENING
    if time_seconds < 7 * 60:
        return TerranPhase.TRANSITION_WINDOW
    return TerranPhase.MIDGAME


def choose_opening(default_build: TerranBuildId, profile: EnemyTechProfile) -> TerranBuildId:
    if profile.worker_rush or profile.proxy or profile.one_base_all_in or profile.ground_flood or profile.early_pressure:
        return TerranBuildId.BIO
    if (
        profile.fast_expand
        and not profile.fast_air
        and not profile.cloak_tech
        and not profile.proxy
        and not profile.one_base_all_in
    ):
        return TerranBuildId.CC_FIRST
    return default_build


def choose_transition(opening_build: TerranBuildId, profile: EnemyTechProfile) -> TransitionDecision:
    if opening_build == TerranBuildId.BIO:
        return TransitionDecision.BIO
    if opening_build == TerranBuildId.MECH:
        return TransitionDecision.MECH
    if profile.tank_air_tvt or profile.ling_bane_muta:
        return TransitionDecision.MECH
    return TransitionDecision.BIO


def threat_state_for_profile(profile: EnemyTechProfile) -> ThreatState:
    if profile.worker_rush or profile.proxy or profile.one_base_all_in:
        return ThreatState.EMERGENCY
    if profile.early_pressure or profile.ground_flood or profile.fast_air or profile.cloak_tech:
        return ThreatState.DEFENSIVE
    return ThreatState.ECONOMIC


def should_force_attack(threat_state: ThreatState, supply_used: int) -> bool:
    return threat_state != ThreatState.EMERGENCY and supply_used >= 185


def should_hold_wall(threat_state: ThreatState, phase: TerranPhase, supply_used: int) -> bool:
    if threat_state == ThreatState.EMERGENCY:
        return True
    if threat_state == ThreatState.DEFENSIVE:
        return phase == TerranPhase.OPENING or supply_used < 145
    return False


def should_commit_attack(
    active_build: TerranBuildId,
    phase: TerranPhase,
    threat_state: ThreatState,
    hold_wall: bool,
    force_attack: bool,
    supply_used: int,
    frontline_units: int,
    medivac_count: int = 0,
) -> bool:
    if force_attack:
        return True
    if threat_state == ThreatState.EMERGENCY:
        return False

    if active_build == TerranBuildId.BIO:
        if hold_wall and supply_used < 145:
            return False
        if frontline_units >= 18 and medivac_count >= 2:
            return True
        return phase != TerranPhase.OPENING and frontline_units >= 26 and supply_used >= 120

    if active_build == TerranBuildId.MECH:
        if hold_wall and supply_used < 150:
            return False
        if frontline_units >= 10:
            return True
        return phase != TerranPhase.OPENING and frontline_units >= 8 and supply_used >= 120

    return False
