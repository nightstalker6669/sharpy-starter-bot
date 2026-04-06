from dataclasses import dataclass, field, replace
from enum import Enum
from typing import TYPE_CHECKING, Dict, Iterable, Optional, Tuple

from sc2.data import Race
from sc2.position import Point2

if TYPE_CHECKING:
    from terranbot.memory import CombatBias, MemoryBias, ProductionBias, ScoutBias


class TerranBuildId(Enum):
    HELLION_BANSHEE = "hellion_banshee"
    TWO_ONE_ONE = "2-1-1"
    BIO = "bio"
    BIO_MINES = "bio_mines"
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
    BIO_MINES = "bio_mines"
    MECH = "mech"


class CombatPosture(Enum):
    HOLD_WALL = "hold_wall"
    STABILIZE = "stabilize"
    MOVE_OUT = "move_out"
    PRESSURE = "pressure"
    RETREAT = "retreat"
    FINISH = "finish"


class ScoutDirective(Enum):
    NONE = "none"
    OPENING_SCV = "opening_scv"
    OPENING_REAPER = "opening_reaper"
    NATURAL_CHECK = "natural_check"
    THIRD_CHECK = "third_check"
    TECH_PATH_CHECK = "tech_path_check"
    HIDDEN_BASE_CHECK = "hidden_base_check"


class DropDirective(Enum):
    NONE = "none"
    START = "start"
    CONTINUE = "continue"
    RECALL = "recall"


class DropPhase(Enum):
    NONE = "none"
    STAGE = "stage"
    LOAD = "load"
    LAUNCH = "launch"
    UNLOAD = "unload"
    HARASS = "harass"
    PICKUP = "pickup"
    RETURN = "return"
    RELEASE = "release"


class DropTargetKind(Enum):
    NONE = "none"
    THIRD_MINERAL = "third_mineral"
    OUTER_EXPANSION = "outer_expansion"
    MAIN_MINERAL = "main_mineral"


class HarassDirective(Enum):
    NONE = "none"
    DENY_THIRD = "deny_third"
    PICK_OFF_DRONES = "pick_off_drones"
    CLEAR_OVERLORDS = "clear_overlords"
    RETREAT_HOME = "retreat_home"


class ThreatEvidenceKind(Enum):
    WORKER_RUSH = "worker_rush"
    PROXY = "proxy"
    PROXY_GATEWAY = "proxy_gateway"
    ONE_BASE_BLINK = "one_base_blink"
    ORACLE_OPENING = "oracle_opening"
    DARK_TEMPLAR = "dark_templar"
    ROBO_MACRO = "robo_macro"
    FAST_THIRD = "fast_third"
    SKYTOSS_PIVOT = "skytoss_pivot"
    POOL_FIRST = "pool_first"
    LING_FLOOD = "ling_flood"
    ROACH_BUST = "roach_bust"
    BANE_HEAVY = "bane_heavy"
    GREEDY_HATCH = "greedy_hatch"
    LAIR_TECH = "lair_tech"
    PRE_SPIRE_SUSPECTED = "pre_spire_suspected"
    SPIRE_MUTA = "spire_muta"
    FAST_AIR = "fast_air"
    CLOAK = "cloak"
    TANK_AIR_TVT = "tank_air_tvt"
    ENEMY_DROP_HARASS = "enemy_drop_harass"
    UNRESOLVED_TECH = "unresolved_tech"
    EARLY_PRESSURE = "early_pressure"


class TvZPlan(Enum):
    UNKNOWN = "unknown"
    POOL_FIRST_PRESSURE = "pool-first pressure"
    LING_FLOOD = "ling flood"
    ROACH_BUST = "roach bust"
    GREEDY_HATCH = "greedy hatch"
    LAIR_TECH = "lair tech"
    PRE_SPIRE_SUSPECTED = "pre-spire suspicion"
    SPIRE_MUTA = "spire/muta"


class TvPPlan(Enum):
    UNKNOWN = "unknown"
    PROXY_GATEWAY = "proxy gateway"
    ONE_BASE_BLINK = "one-base blink"
    ORACLE_OPENING = "oracle opening"
    DARK_TEMPLAR = "dark templar"
    ROBO_MACRO = "robo macro"
    FAST_THIRD = "fast third"
    SKYTOSS_PIVOT = "skytoss pivot"


class TvPAirBranch(Enum):
    DOUBLE_BANSHEE = "double_banshee"
    BANSHEE_RAVEN = "banshee_raven"


@dataclass(frozen=True)
class ThreatEvidence:
    kind: ThreatEvidenceKind
    observed_at: float
    expires_at: float
    detail: str

    @property
    def is_active(self) -> bool:
        return self.expires_at > self.observed_at


@dataclass(frozen=True)
class ProductionDemand:
    barracks: int = 0
    factories: int = 0
    starports: int = 0
    engineering_bays: int = 0
    armories: int = 0
    bunkers: int = 0
    missile_turrets: int = 0
    barracks_techlabs: int = 0
    barracks_reactors: int = 0
    factory_techlabs: int = 0
    factory_reactors: int = 0
    starport_techlabs: int = 0
    starport_reactors: int = 0
    medivac_min: int = 0
    raven_target: int = 0
    viking_target: int = 0
    banshee_target: int = 0
    tank_target: int = 0
    widow_mine_target: int = 0
    defensive_mine_target: int = 0
    vision_mine_target: int = 0
    marauder_target: int = 0
    marine_target: int = 0
    gas_min: Optional[int] = None
    gas_max: Optional[int] = None
    take_third: bool = False
    take_fourth: bool = False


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
    enemy_drop_harass: bool = False
    ling_bane_muta: bool = False
    bane_heavy: bool = False
    unresolved_tech: bool = False
    pre_spire_suspected: bool = False
    main_tech_stale: bool = False
    enemy_expansions: int = 1
    enemy_gases: int = 0
    tvz_plan: TvZPlan = TvZPlan.UNKNOWN
    tvp_plan: TvPPlan = TvPPlan.UNKNOWN
    evidence: Tuple[ThreatEvidence, ...] = ()


@dataclass
class TerranLayoutProfile:
    wall_depots: Tuple[Point2, ...] = ()
    wall_barracks: Optional[Point2] = None
    barracks_slots: Tuple[Point2, ...] = ()
    factory_slots: Tuple[Point2, ...] = ()
    starport_slots: Tuple[Point2, ...] = ()
    bunker_positions: Tuple[Point2, ...] = ()
    turret_positions: Tuple[Point2, ...] = ()
    defensive_mine_positions: Tuple[Point2, ...] = ()
    reservation_errors: Tuple[str, ...] = ()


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
    detection_ready: bool = False
    need_anti_air: bool = False
    take_fast_third: bool = False
    transition_to_bio: bool = False
    transition_to_mech: bool = False
    force_attack: bool = False
    need_midgame_scout: bool = False
    bank_scans: bool = False
    combat_posture: CombatPosture = CombatPosture.STABILIZE
    scout_directive: ScoutDirective = ScoutDirective.NONE
    harass_directive: HarassDirective = HarassDirective.NONE
    last_confirmed_scout: str = "No scout confirmation"
    tvp_plan: TvPPlan = TvPPlan.UNKNOWN
    starport_branch: TvPAirBranch = TvPAirBranch.DOUBLE_BANSHEE
    next_move_out: str = "Hold position"
    harass_status: str = "Hold harass units"
    muta_safety_ready: bool = False
    drop_enabled: bool = False
    drop_phase: DropPhase = DropPhase.NONE
    drop_target: DropTargetKind = DropTargetKind.NONE
    drop_status: str = "Drop unavailable"
    drop_cooldown_until: float = 0.0
    drop_cargo_size: int = 0
    defensive_mines_ready: int = 0
    vision_mines_ready: int = 0
    memory_source: str = "none"
    memory_confidence: float = 0.0
    opening_bias: str = "default"
    scout_bias: str = "default"
    memory_production_bias: str = "default"
    memory_combat_bias: str = "default"
    production_demand: ProductionDemand = field(default_factory=ProductionDemand)


@dataclass(frozen=True)
class CombatDecision:
    posture: CombatPosture
    should_attack: bool
    force_attack: bool
    next_move_out: str
    harass_directive: HarassDirective = HarassDirective.NONE
    harass_status: str = "Hold harass units"
    muta_safety_ready: bool = False


@dataclass(frozen=True)
class DropMission:
    directive: DropDirective = DropDirective.NONE
    phase: DropPhase = DropPhase.NONE
    target: DropTargetKind = DropTargetKind.NONE
    status: str = "Drop unavailable"
    enabled: bool = False
    cooldown_until: float = 0.0
    cargo_size: int = 0
    refresh_required: bool = False


BUILD_LABELS = {
    TerranBuildId.HELLION_BANSHEE: "Hellion-Banshee",
    TerranBuildId.TWO_ONE_ONE: "2-1-1",
    TerranBuildId.BIO: "Bio",
    TerranBuildId.BIO_MINES: "Bio Mines",
    TerranBuildId.MECH: "Mech",
    TerranBuildId.CC_FIRST: "CC First",
    TerranBuildId.AIR: "1-1-1 Banshee",
}

DROP_TARGET_LABELS = {
    DropTargetKind.NONE: "none",
    DropTargetKind.THIRD_MINERAL: "third",
    DropTargetKind.OUTER_EXPANSION: "outer",
    DropTargetKind.MAIN_MINERAL: "main",
}


def build_label(build_id: Optional[TerranBuildId]) -> str:
    if build_id is None:
        return "Unknown"
    return BUILD_LABELS.get(build_id, build_id.value)


def drop_target_label(target: Optional[DropTargetKind]) -> str:
    if target is None:
        return "none"
    return DROP_TARGET_LABELS.get(target, target.value)


def default_opening_for_race(enemy_race: Race) -> TerranBuildId:
    if enemy_race == Race.Zerg:
        return TerranBuildId.HELLION_BANSHEE
    return TerranBuildId.AIR


def is_bio_style_build(build_id: Optional[TerranBuildId]) -> bool:
    return build_id in {TerranBuildId.BIO, TerranBuildId.BIO_MINES}


def tvp_air_branch(profile: EnemyTechProfile) -> TvPAirBranch:
    if profile.enemy_race != Race.Protoss:
        return TvPAirBranch.DOUBLE_BANSHEE
    if (
        profile.proxy
        or profile.one_base_all_in
        or profile.fast_air
        or profile.unresolved_tech
        or profile.tvp_plan in {
            TvPPlan.PROXY_GATEWAY,
            TvPPlan.ONE_BASE_BLINK,
            TvPPlan.ORACLE_OPENING,
            TvPPlan.DARK_TEMPLAR,
            TvPPlan.SKYTOSS_PIVOT,
        }
    ):
        return TvPAirBranch.BANSHEE_RAVEN
    return TvPAirBranch.DOUBLE_BANSHEE


def prefer_bio_mines(profile: EnemyTechProfile, phase: TerranPhase) -> bool:
    if profile.enemy_race == Race.Protoss:
        return True
    if profile.enemy_race == Race.Zerg:
        if profile.tvz_plan in {TvZPlan.LING_FLOOD, TvZPlan.ROACH_BUST} or profile.bane_heavy:
            return True
        if (
            phase == TerranPhase.MIDGAME
            and profile.enemy_expansions >= 3
            and not profile.fast_air
            and not profile.pre_spire_suspected
            and profile.tvz_plan not in {TvZPlan.LAIR_TECH, TvZPlan.PRE_SPIRE_SUSPECTED, TvZPlan.SPIRE_MUTA}
            and not profile.one_base_all_in
        ):
            return True
        return False
    if profile.enemy_race == Race.Terran:
        return not profile.tank_air_tvt and (profile.ground_flood or profile.early_pressure or profile.enemy_drop_harass)
    return False


def tvp_detection_ready(
    profile: EnemyTechProfile,
    raven_count: int,
    engineering_bays_ready: int,
    missile_turrets_ready: int,
    scan_bank_ready: bool,
) -> bool:
    if profile.enemy_race != Race.Protoss:
        return True
    if profile.tvp_plan == TvPPlan.DARK_TEMPLAR:
        return (
            raven_count >= 1
            or (engineering_bays_ready >= 1 and missile_turrets_ready >= 4)
            or (scan_bank_ready and engineering_bays_ready >= 1 and missile_turrets_ready >= 2)
        )
    if profile.tvp_plan == TvPPlan.ORACLE_OPENING:
        return raven_count >= 1 or missile_turrets_ready >= 2 or scan_bank_ready
    if profile.tvp_plan in {TvPPlan.PROXY_GATEWAY, TvPPlan.ONE_BASE_BLINK}:
        return raven_count >= 1 or scan_bank_ready
    if profile.unresolved_tech:
        return raven_count >= 1 or scan_bank_ready or (engineering_bays_ready >= 1 and missile_turrets_ready >= 2)
    return True


def phase_for_time(time_seconds: float) -> TerranPhase:
    if time_seconds < 4.5 * 60:
        return TerranPhase.OPENING
    if time_seconds < 7 * 60:
        return TerranPhase.TRANSITION_WINDOW
    return TerranPhase.MIDGAME


def choose_opening(
    default_build: TerranBuildId,
    profile: EnemyTechProfile,
    memory_bias: Optional["MemoryBias"] = None,
) -> TerranBuildId:
    if (
        default_build == TerranBuildId.HELLION_BANSHEE
        and profile.enemy_race == Race.Zerg
        and (
            profile.worker_rush
            or profile.tvz_plan in {TvZPlan.POOL_FIRST_PRESSURE, TvZPlan.LING_FLOOD, TvZPlan.ROACH_BUST}
            or profile.one_base_all_in
            or profile.early_pressure
        )
    ):
        return TerranBuildId.TWO_ONE_ONE
    if profile.enemy_race == Race.Protoss:
        if memory_bias is not None and memory_bias.opening_override is not None:
            return memory_bias.opening_override
        return default_build
    if profile.worker_rush or profile.proxy or profile.one_base_all_in or profile.ground_flood or profile.early_pressure:
        return TerranBuildId.BIO
    if memory_bias is not None and memory_bias.opening_override is not None:
        return memory_bias.opening_override
    return default_build


def choose_transition(opening_build: TerranBuildId, profile: EnemyTechProfile) -> TransitionDecision:
    if opening_build == TerranBuildId.MECH:
        return TransitionDecision.MECH
    if prefer_bio_mines(profile, TerranPhase.TRANSITION_WINDOW):
        return TransitionDecision.BIO_MINES
    if opening_build in {
        TerranBuildId.HELLION_BANSHEE,
        TerranBuildId.TWO_ONE_ONE,
        TerranBuildId.AIR,
        TerranBuildId.BIO,
        TerranBuildId.CC_FIRST,
        TerranBuildId.BIO_MINES,
    }:
        return TransitionDecision.BIO
    return TransitionDecision.BIO


def threat_state_for_profile(profile: EnemyTechProfile) -> ThreatState:
    if profile.worker_rush or profile.proxy or profile.one_base_all_in:
        return ThreatState.EMERGENCY
    if profile.enemy_race == Race.Protoss and profile.tvp_plan in {
        TvPPlan.PROXY_GATEWAY,
        TvPPlan.ONE_BASE_BLINK,
        TvPPlan.ORACLE_OPENING,
        TvPPlan.DARK_TEMPLAR,
        TvPPlan.SKYTOSS_PIVOT,
    }:
        return ThreatState.DEFENSIVE
    if profile.early_pressure or profile.ground_flood or profile.fast_air or profile.cloak_tech or profile.ling_bane_muta:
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


def should_release_builder(is_constructing: bool, has_orders: bool) -> bool:
    return not is_constructing and not has_orders


def drop_main_army_floor(combat_posture: CombatPosture, attacking_units: int) -> int:
    if combat_posture == CombatPosture.MOVE_OUT:
        return 14 if attacking_units == 0 else 10
    if combat_posture == CombatPosture.PRESSURE:
        return 10
    if combat_posture == CombatPosture.STABILIZE:
        return 12
    return 14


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

    if active_build in {TerranBuildId.BIO, TerranBuildId.BIO_MINES}:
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


def muta_safety_required(profile: EnemyTechProfile) -> bool:
    return profile.enemy_race == Race.Zerg and (
        profile.pre_spire_suspected
        or profile.tvz_plan in {TvZPlan.PRE_SPIRE_SUSPECTED, TvZPlan.LAIR_TECH, TvZPlan.SPIRE_MUTA}
    )


def muta_safety_ready(
    profile: EnemyTechProfile,
    marine_count: int,
    medivac_count: int,
    engineering_bays_ready: int,
    missile_turrets_ready: int,
) -> bool:
    if not muta_safety_required(profile):
        return True
    return (
        marine_count >= 20
        and medivac_count >= 2
        and engineering_bays_ready >= 1
        and missile_turrets_ready >= 2
    )


class IntelController:
    def __init__(self):
        self._evidence: Dict[ThreatEvidenceKind, ThreatEvidence] = {}

    def observe(self, kind: ThreatEvidenceKind, now: float, duration: float, detail: str):
        current = self._evidence.get(kind)
        if current is None:
            observed_at = now
        else:
            observed_at = current.observed_at
        self._evidence[kind] = ThreatEvidence(kind, observed_at, now + duration, detail)

    def expire(self, now: float):
        expired = [kind for kind, evidence in self._evidence.items() if evidence.expires_at <= now]
        for kind in expired:
            del self._evidence[kind]

    def active_evidence(self, now: float) -> Tuple[ThreatEvidence, ...]:
        self.expire(now)
        return tuple(sorted(self._evidence.values(), key=lambda evidence: evidence.observed_at))

    def has(self, kind: ThreatEvidenceKind, now: float) -> bool:
        evidence = self._evidence.get(kind)
        return evidence is not None and evidence.expires_at > now

    def last_detail(self, kind: ThreatEvidenceKind) -> str:
        evidence = self._evidence.get(kind)
        if evidence is None:
            return ""
        return evidence.detail

    def tvz_plan(self, now: float) -> TvZPlan:
        if self.has(ThreatEvidenceKind.SPIRE_MUTA, now):
            return TvZPlan.SPIRE_MUTA
        if self.has(ThreatEvidenceKind.ROACH_BUST, now):
            return TvZPlan.ROACH_BUST
        if self.has(ThreatEvidenceKind.LING_FLOOD, now):
            return TvZPlan.LING_FLOOD
        if self.has(ThreatEvidenceKind.PRE_SPIRE_SUSPECTED, now):
            return TvZPlan.PRE_SPIRE_SUSPECTED
        if self.has(ThreatEvidenceKind.LAIR_TECH, now):
            return TvZPlan.LAIR_TECH
        if self.has(ThreatEvidenceKind.GREEDY_HATCH, now):
            return TvZPlan.GREEDY_HATCH
        if self.has(ThreatEvidenceKind.POOL_FIRST, now):
            return TvZPlan.POOL_FIRST_PRESSURE
        return TvZPlan.UNKNOWN

    def tvp_plan(self, now: float) -> TvPPlan:
        if self.has(ThreatEvidenceKind.DARK_TEMPLAR, now):
            return TvPPlan.DARK_TEMPLAR
        if self.has(ThreatEvidenceKind.ONE_BASE_BLINK, now):
            return TvPPlan.ONE_BASE_BLINK
        if self.has(ThreatEvidenceKind.PROXY_GATEWAY, now):
            return TvPPlan.PROXY_GATEWAY
        if self.has(ThreatEvidenceKind.SKYTOSS_PIVOT, now):
            return TvPPlan.SKYTOSS_PIVOT
        if self.has(ThreatEvidenceKind.ORACLE_OPENING, now):
            return TvPPlan.ORACLE_OPENING
        if self.has(ThreatEvidenceKind.ROBO_MACRO, now):
            return TvPPlan.ROBO_MACRO
        if self.has(ThreatEvidenceKind.FAST_THIRD, now):
            return TvPPlan.FAST_THIRD
        return TvPPlan.UNKNOWN

    def scout_directive(
        self,
        enemy_race: Race,
        phase: TerranPhase,
        now: float,
        supply_used: int,
        main_staleness: float,
        natural_staleness: float,
        third_staleness: float,
        hidden_staleness: float,
        scout_bias: Optional["ScoutBias"] = None,
    ) -> ScoutDirective:
        if phase == TerranPhase.OPENING:
            return ScoutDirective.OPENING_REAPER

        if enemy_race == Race.Zerg:
            live_tech_resolved = (
                self.has(ThreatEvidenceKind.SPIRE_MUTA, now)
                or self.has(ThreatEvidenceKind.PRE_SPIRE_SUSPECTED, now)
                or self.has(ThreatEvidenceKind.LAIR_TECH, now)
                or self.has(ThreatEvidenceKind.UNRESOLVED_TECH, now)
            )
            if live_tech_resolved:
                return ScoutDirective.TECH_PATH_CHECK
            if scout_bias is not None and scout_bias.pressure_watch and natural_staleness > 18:
                return ScoutDirective.NATURAL_CHECK
            if scout_bias is not None and scout_bias.tech_path_early and now >= 4 * 60 and main_staleness > 24:
                return ScoutDirective.TECH_PATH_CHECK
            if scout_bias is not None and scout_bias.greed_watch and third_staleness > 24:
                return ScoutDirective.THIRD_CHECK
            if scout_bias is not None and scout_bias.greed_watch and hidden_staleness > 55 and now >= 5 * 60:
                return ScoutDirective.HIDDEN_BASE_CHECK
            if now >= 5 * 60 and main_staleness > 35:
                return ScoutDirective.TECH_PATH_CHECK
            if third_staleness > 40:
                return ScoutDirective.THIRD_CHECK
            if natural_staleness > 30:
                return ScoutDirective.NATURAL_CHECK
            if hidden_staleness > 70:
                return ScoutDirective.HIDDEN_BASE_CHECK
            if main_staleness > 55:
                return ScoutDirective.TECH_PATH_CHECK

        if enemy_race == Race.Protoss:
            tech_resolved = self.tvp_plan(now) != TvPPlan.UNKNOWN
            if self.has(ThreatEvidenceKind.PROXY_GATEWAY, now) and natural_staleness > 12:
                return ScoutDirective.NATURAL_CHECK
            if self.has(ThreatEvidenceKind.UNRESOLVED_TECH, now) and now >= 4 * 60 and main_staleness > 22:
                return ScoutDirective.TECH_PATH_CHECK
            if not tech_resolved and now >= 4 * 60 and main_staleness > 20:
                return ScoutDirective.TECH_PATH_CHECK
            if self.has(ThreatEvidenceKind.FAST_THIRD, now) and third_staleness > 26:
                return ScoutDirective.THIRD_CHECK
            if self.has(ThreatEvidenceKind.DARK_TEMPLAR, now) or self.has(ThreatEvidenceKind.ORACLE_OPENING, now):
                return ScoutDirective.TECH_PATH_CHECK
            if natural_staleness > 28:
                return ScoutDirective.NATURAL_CHECK
            if third_staleness > 45 and self.has(ThreatEvidenceKind.FAST_THIRD, now):
                return ScoutDirective.THIRD_CHECK
            if hidden_staleness > 85:
                return ScoutDirective.HIDDEN_BASE_CHECK
            if main_staleness > 50:
                return ScoutDirective.TECH_PATH_CHECK

        if scout_bias is not None and scout_bias.pressure_watch and natural_staleness > 30:
            return ScoutDirective.NATURAL_CHECK
        if scout_bias is not None and scout_bias.greed_watch and third_staleness > 40:
            return ScoutDirective.THIRD_CHECK
        if scout_bias is not None and scout_bias.tech_path_early and main_staleness > 55:
            return ScoutDirective.TECH_PATH_CHECK
        if natural_staleness > 45:
            return ScoutDirective.NATURAL_CHECK
        if third_staleness > 60:
            return ScoutDirective.THIRD_CHECK
        if main_staleness > 75 or supply_used >= 120:
            return ScoutDirective.TECH_PATH_CHECK
        if hidden_staleness > 90:
            return ScoutDirective.HIDDEN_BASE_CHECK
        return ScoutDirective.NONE

    def last_confirmed_scout(self, now: float, enemy_race: Race, expansions: int) -> str:
        if enemy_race == Race.Zerg:
            plan = self.tvz_plan(now)
            if plan != TvZPlan.UNKNOWN:
                return plan.value
        if enemy_race == Race.Protoss:
            plan = self.tvp_plan(now)
            if plan != TvPPlan.UNKNOWN:
                return plan.value
        if expansions >= 3:
            return "Greedy third confirmed"
        if expansions >= 2:
            return "Natural confirmed"
        if self.has(ThreatEvidenceKind.CLOAK, now):
            return "Cloak tech confirmed"
        if self.has(ThreatEvidenceKind.FAST_AIR, now):
            return "Fast air confirmed"
        if self.has(ThreatEvidenceKind.UNRESOLVED_TECH, now):
            return "Tech still unresolved"
        return "Low-information state"


class ProductionController:
    def build_demand(
        self,
        opening_build: TerranBuildId,
        active_build: TerranBuildId,
        phase: TerranPhase,
        profile: EnemyTechProfile,
        posture: CombatPosture,
        supply_used: int,
        now: float = 0.0,
        townhall_count: int = 0,
        memory_bias: Optional["MemoryBias"] = None,
    ) -> ProductionDemand:
        anti_air_early = profile.tvz_plan in {
            TvZPlan.LAIR_TECH,
            TvZPlan.PRE_SPIRE_SUSPECTED,
            TvZPlan.SPIRE_MUTA,
        } or profile.pre_spire_suspected
        tvp_safety = profile.enemy_race == Race.Protoss and profile.tvp_plan in {
            TvPPlan.PROXY_GATEWAY,
            TvPPlan.ONE_BASE_BLINK,
            TvPPlan.ORACLE_OPENING,
            TvPPlan.DARK_TEMPLAR,
        }

        demand: ProductionDemand
        if opening_build == TerranBuildId.HELLION_BANSHEE and phase == TerranPhase.OPENING:
            demand = ProductionDemand(
                barracks=1,
                factories=1,
                starports=1,
                engineering_bays=1 if anti_air_early and supply_used >= 68 else 0,
                bunkers=1 if profile.early_pressure or posture == CombatPosture.HOLD_WALL else 0,
                barracks_reactors=0,
                factory_techlabs=0,
                factory_reactors=1,
                starport_techlabs=1,
                starport_reactors=0,
                medivac_min=0,
                banshee_target=2,
                tank_target=0,
                marine_target=18,
                gas_min=3,
                gas_max=4,
            )
            return self._apply_memory_bias(
                demand,
                opening_build=opening_build,
                active_build=active_build,
                phase=phase,
                profile=profile,
                posture=posture,
                supply_used=supply_used,
                now=now,
                townhall_count=townhall_count,
                memory_bias=memory_bias,
            )

        if opening_build == TerranBuildId.AIR and phase == TerranPhase.OPENING:
            branch = tvp_air_branch(profile)
            starports = 1
            engineering_bays = 0
            missile_turrets = 0
            tank_target = 0
            marine_target = 8
            bunker_target = 0
            viking_target = 2 if profile.fast_air else 0
            starport_techlabs = 1
            starport_reactors = 0
            raven_target = 1 if branch == TvPAirBranch.BANSHEE_RAVEN else 0
            banshee_target = 1 if branch == TvPAirBranch.BANSHEE_RAVEN else 2
            gas_min = 3
            gas_max = 6
            if profile.enemy_race == Race.Protoss:
                marine_target = 20
                if profile.tvp_plan in {TvPPlan.PROXY_GATEWAY, TvPPlan.ONE_BASE_BLINK}:
                    tank_target = 1
                    bunker_target = 1
                    marine_target = max(marine_target, 24)
                    gas_max = min(gas_max, 4)
                if profile.tvp_plan == TvPPlan.DARK_TEMPLAR:
                    tank_target = max(tank_target, 1)
                    bunker_target = max(bunker_target, 1)
                    marine_target = max(marine_target, 24)
                    raven_target = max(raven_target, 2 if supply_used >= 60 or now >= 4.5 * 60 else 1)
                    gas_min = min(gas_min, 2)
                    gas_max = min(gas_max, 4)
                if profile.tvp_plan == TvPPlan.DARK_TEMPLAR and (supply_used >= 52 or now >= 3.75 * 60):
                    engineering_bays = 1
                    missile_turrets = 4 if townhall_count >= 2 else 2
                    if supply_used >= 60 or now >= 4.5 * 60:
                        starports = max(starports, 2)
                        starport_reactors = max(starport_reactors, 1)
                elif profile.tvp_plan == TvPPlan.ORACLE_OPENING and (supply_used >= 56 or now >= 4 * 60):
                    engineering_bays = 1
                    missile_turrets = 2 if townhall_count >= 2 else 0
                    bunker_target = max(bunker_target, 1 if posture == CombatPosture.HOLD_WALL else 0)
                    marine_target = max(marine_target, 22)
                    gas_max = min(gas_max, 4)
                elif profile.unresolved_tech and (supply_used >= 48 or now >= 3.5 * 60):
                    engineering_bays = 1
                    bunker_target = max(bunker_target, 1 if townhall_count >= 2 or posture == CombatPosture.HOLD_WALL else 0)
                    missile_turrets = 0
                    if townhall_count >= 2 and (supply_used >= 56 or now >= 4 * 60):
                        missile_turrets = 2
                    if townhall_count >= 2 and (supply_used >= 64 or now >= 4.5 * 60):
                        missile_turrets = 4
                    tank_target = max(tank_target, 1)
                    marine_target = max(marine_target, 24)
                    raven_target = max(raven_target, 2 if supply_used >= 64 or now >= 4.5 * 60 else 1)
                    gas_min = min(gas_min, 2)
                    gas_max = min(gas_max, 4)
                    if supply_used >= 56 or now >= 4 * 60:
                        starports = max(starports, 2)
                        starport_reactors = max(starport_reactors, 1)
                if profile.tvp_plan == TvPPlan.SKYTOSS_PIVOT:
                    engineering_bays = max(engineering_bays, 2 if supply_used >= 68 or now >= 5 * 60 else 1)
                    missile_turrets = max(missile_turrets, 4 if townhall_count >= 2 else 2)
                    viking_target = max(viking_target, 6 if supply_used >= 68 or now >= 5 * 60 else 4)
                    if supply_used >= 56 or now >= 4 * 60:
                        starports = 2
                        starport_reactors = 1
                    if supply_used >= 70 or now >= 5 * 60:
                        starports = 3
                        starport_reactors = 2
                elif profile.fast_air:
                    engineering_bays = max(engineering_bays, 1)
                    missile_turrets = max(missile_turrets, 2 if townhall_count >= 2 else 0)
                    viking_target = max(viking_target, 2)
                    if supply_used >= 56 or now >= 4 * 60:
                        starports = 2
                        starport_reactors = 1
            demand = ProductionDemand(
                barracks=1,
                factories=1,
                starports=starports,
                engineering_bays=engineering_bays,
                bunkers=max(
                    bunker_target,
                    1 if profile.early_pressure or profile.tvp_plan in {TvPPlan.PROXY_GATEWAY, TvPPlan.ONE_BASE_BLINK} else 0,
                ),
                missile_turrets=missile_turrets,
                barracks_reactors=0,
                factory_techlabs=1,
                starport_techlabs=starport_techlabs,
                starport_reactors=starport_reactors,
                medivac_min=0,
                raven_target=raven_target,
                banshee_target=banshee_target,
                viking_target=viking_target,
                tank_target=tank_target,
                marine_target=marine_target,
                gas_min=gas_min,
                gas_max=gas_max,
            )
            return self._apply_memory_bias(
                demand,
                opening_build=opening_build,
                active_build=active_build,
                phase=phase,
                profile=profile,
                posture=posture,
                supply_used=supply_used,
                now=now,
                townhall_count=townhall_count,
                memory_bias=memory_bias,
            )

        if active_build in {TerranBuildId.BIO, TerranBuildId.BIO_MINES}:
            is_bio_mines = active_build == TerranBuildId.BIO_MINES
            starports = 1
            force_starport_reactors = 0
            if (
                phase != TerranPhase.OPENING
                or supply_used >= 90
                or profile.fast_air
                or profile.ling_bane_muta
                or opening_build == TerranBuildId.HELLION_BANSHEE
                or is_bio_mines
            ):
                starports = 2
            barracks = 3 if phase == TerranPhase.OPENING else 5
            if supply_used >= 90:
                barracks = 6
            if supply_used >= 130:
                barracks = 7
            medivac_min = 2 if phase == TerranPhase.OPENING else 4
            if supply_used >= 95 or posture in {CombatPosture.MOVE_OUT, CombatPosture.PRESSURE, CombatPosture.FINISH}:
                medivac_min = 6
            if supply_used >= 140:
                medivac_min = max(medivac_min, 8)
            if opening_build == TerranBuildId.HELLION_BANSHEE and phase != TerranPhase.OPENING:
                medivac_min = max(medivac_min, 6 if supply_used >= 85 else 4)
            gas_min = 2 if phase == TerranPhase.OPENING else 4
            gas_max = 4 if phase == TerranPhase.OPENING else 8

            engineering_bays = 0
            if (
                supply_used >= 80
                or phase == TerranPhase.MIDGAME
                or anti_air_early
            ):
                engineering_bays = 1
            if supply_used >= 120 or profile.fast_air or profile.tvz_plan == TvZPlan.SPIRE_MUTA:
                engineering_bays = 2
            if profile.enemy_race == Race.Protoss:
                if supply_used >= 78 or profile.tvp_plan in {TvPPlan.ORACLE_OPENING, TvPPlan.DARK_TEMPLAR, TvPPlan.SKYTOSS_PIVOT}:
                    engineering_bays = max(engineering_bays, 1)
                if (
                    supply_used >= 110
                    or profile.tvp_plan == TvPPlan.SKYTOSS_PIVOT
                    or (profile.fast_air and supply_used >= 95)
                ):
                    engineering_bays = max(engineering_bays, 2)
                if profile.tvp_plan in {TvPPlan.DARK_TEMPLAR, TvPPlan.ORACLE_OPENING} or (
                    profile.unresolved_tech and now >= 4 * 60
                ):
                    engineering_bays = max(engineering_bays, 1)

            barracks_techlabs = 1
            if supply_used >= 90 or anti_air_early:
                barracks_techlabs = 2
            barracks_reactors = max(2, barracks - barracks_techlabs)

            missile_turrets = 0
            if profile.cloak_tech or profile.fast_air or anti_air_early:
                missile_turrets = 2
            if profile.tvz_plan == TvZPlan.SPIRE_MUTA:
                missile_turrets = 4
            if profile.enemy_race == Race.Protoss:
                if profile.tvp_plan == TvPPlan.DARK_TEMPLAR:
                    missile_turrets = max(missile_turrets, 4 if townhall_count >= 2 else 2)
                    if townhall_count >= 3 or supply_used >= 100:
                        missile_turrets = max(missile_turrets, 6)
                elif profile.tvp_plan == TvPPlan.ORACLE_OPENING and townhall_count >= 2:
                    missile_turrets = max(missile_turrets, 2)
                if profile.unresolved_tech and now >= 4 * 60 and townhall_count >= 2:
                    missile_turrets = max(missile_turrets, 2)
                if profile.tvp_plan == TvPPlan.SKYTOSS_PIVOT:
                    missile_turrets = max(missile_turrets, 4 if townhall_count >= 2 else 2)
                    if townhall_count >= 2 and (supply_used >= 95 or phase != TerranPhase.OPENING):
                        missile_turrets = max(missile_turrets, 6)
                    if townhall_count >= 3 or supply_used >= 130:
                        missile_turrets = max(missile_turrets, 6)
                elif profile.fast_air and townhall_count >= 3:
                    missile_turrets = max(missile_turrets, 4)

            viking_target = 0
            if profile.enemy_race != Race.Zerg and (profile.fast_air or profile.tank_air_tvt):
                viking_target = 4
            if profile.enemy_race == Race.Protoss and profile.tvp_plan == TvPPlan.SKYTOSS_PIVOT:
                if supply_used < 130:
                    viking_target = max(viking_target, 6)
                else:
                    viking_target = max(viking_target, 8)

            raven_target = 1 if profile.cloak_tech else 0
            if profile.enemy_race == Race.Protoss and (
                profile.unresolved_tech
                or profile.tvp_plan in {
                    TvPPlan.PROXY_GATEWAY,
                    TvPPlan.ONE_BASE_BLINK,
                    TvPPlan.ORACLE_OPENING,
                    TvPPlan.DARK_TEMPLAR,
                }
            ):
                raven_target = max(raven_target, 1)
            if profile.enemy_race == Race.Protoss and profile.tvp_plan == TvPPlan.DARK_TEMPLAR:
                raven_target = max(raven_target, 2)
                if supply_used < 120:
                    medivac_min = 0
            if profile.enemy_race == Race.Protoss and profile.unresolved_tech and now >= 4 * 60 and supply_used < 110:
                medivac_min = 0
            if profile.enemy_race == Race.Protoss and profile.tvp_plan == TvPPlan.SKYTOSS_PIVOT:
                raven_target = max(raven_target, 2 if supply_used >= 90 or phase != TerranPhase.OPENING else 1)

            factories = 2 if is_bio_mines else 1
            factory_reactors = 1 if is_bio_mines else 0
            tank_target = 4
            marauder_target = 12
            marine_target = 80 if not anti_air_early else 96
            take_third = posture not in {CombatPosture.HOLD_WALL, CombatPosture.RETREAT} and not profile.one_base_all_in
            if profile.enemy_race == Race.Protoss:
                if profile.unresolved_tech:
                    tank_target = max(tank_target, 2)
                    marine_target = max(marine_target, 96)
                    if supply_used >= 64 or now >= 4 * 60:
                        starports = max(starports, 2)
                        force_starport_reactors = max(force_starport_reactors, 1)
                    raven_target = max(raven_target, 2 if supply_used >= 72 or now >= 4.5 * 60 else 1)
                    if supply_used < 120 and now < 6 * 60:
                        medivac_min = 0
                    if now < 6 * 60:
                        gas_min = min(gas_min, 3)
                        gas_max = min(gas_max, 4)
                if profile.tvp_plan in {TvPPlan.PROXY_GATEWAY, TvPPlan.ONE_BASE_BLINK}:
                    take_third = False
                    tank_target = max(tank_target, 4)
                    marine_target = max(marine_target, 96)
                    gas_max = min(gas_max, 4)
                elif profile.tvp_plan in {TvPPlan.ORACLE_OPENING, TvPPlan.DARK_TEMPLAR} and supply_used < 100:
                    take_third = False
                    tank_target = max(tank_target, 2)
                    marine_target = max(marine_target, 96)
                    gas_min = min(gas_min, 3)
                    gas_max = min(gas_max, 4)
                elif profile.unresolved_tech and now >= 4 * 60 and supply_used < 95:
                    take_third = False
                    tank_target = max(tank_target, 2)
                    marine_target = max(marine_target, 96)
                elif profile.tvp_plan == TvPPlan.FAST_THIRD and posture not in {CombatPosture.HOLD_WALL, CombatPosture.RETREAT}:
                    take_third = True
                if profile.tvp_plan == TvPPlan.SKYTOSS_PIVOT:
                    tank_target = max(tank_target, 3)
                    marine_target = max(marine_target, 112)
                    starports = max(starports, 3 if supply_used >= 80 or phase != TerranPhase.OPENING else 2)
                    medivac_min = 0 if supply_used < 130 else min(medivac_min, 2)
                if is_bio_mines:
                    marauder_target = 8

            defensive_mine_target = 0
            vision_mine_target = 0
            widow_mine_target = 0
            if is_bio_mines:
                defensive_mine_target = 2 if townhall_count < 3 else 4
                vision_mine_target = 0 if townhall_count < 2 else (1 if townhall_count == 2 else 2)
                if phase == TerranPhase.MIDGAME and posture in {CombatPosture.MOVE_OUT, CombatPosture.PRESSURE, CombatPosture.FINISH} and townhall_count >= 3:
                    vision_mine_target = 4
                if profile.enemy_race == Race.Protoss:
                    if profile.tvp_plan in {TvPPlan.PROXY_GATEWAY, TvPPlan.ONE_BASE_BLINK}:
                        defensive_mine_target = 4
                        vision_mine_target = 0
                    elif profile.tvp_plan in {TvPPlan.ORACLE_OPENING, TvPPlan.DARK_TEMPLAR}:
                        defensive_mine_target = max(defensive_mine_target, 2)
                        vision_mine_target = min(vision_mine_target, 1)
                    elif profile.tvp_plan == TvPPlan.SKYTOSS_PIVOT:
                        defensive_mine_target = max(defensive_mine_target, 4)
                        vision_mine_target = max(vision_mine_target, 2)
                elif profile.enemy_race == Race.Zerg and (
                    profile.tvz_plan in {TvZPlan.LING_FLOOD, TvZPlan.ROACH_BUST} or profile.bane_heavy
                ):
                    defensive_mine_target = max(defensive_mine_target, 4)
                    vision_mine_target = max(vision_mine_target, 1 if townhall_count >= 2 else 0)
                elif profile.enemy_race == Race.Terran and (profile.ground_flood or profile.enemy_drop_harass):
                    defensive_mine_target = max(defensive_mine_target, 4)
                    vision_mine_target = max(vision_mine_target, 2 if townhall_count >= 3 else 1)
                widow_mine_target = defensive_mine_target + vision_mine_target

            starport_techlabs = 1 if profile.cloak_tech or opening_build == TerranBuildId.HELLION_BANSHEE or raven_target >= 1 else 0
            starport_reactors = 1 if not profile.cloak_tech else 0
            starport_reactors = max(starport_reactors, force_starport_reactors)
            if profile.enemy_race == Race.Protoss and profile.tvp_plan == TvPPlan.SKYTOSS_PIVOT:
                starport_techlabs = max(starport_techlabs, 1)
                if starports >= 3:
                    starport_reactors = max(starport_reactors, 2)

            demand = ProductionDemand(
                barracks=barracks,
                factories=factories,
                starports=starports,
                engineering_bays=engineering_bays,
                armories=1 if engineering_bays == 2 else 0,
                bunkers=1
                if posture in {CombatPosture.HOLD_WALL, CombatPosture.STABILIZE}
                or profile.tvp_plan in {TvPPlan.PROXY_GATEWAY, TvPPlan.ONE_BASE_BLINK}
                else 0,
                missile_turrets=missile_turrets,
                barracks_techlabs=barracks_techlabs,
                barracks_reactors=barracks_reactors,
                factory_techlabs=1,
                factory_reactors=factory_reactors,
                starport_techlabs=starport_techlabs,
                starport_reactors=starport_reactors,
                medivac_min=medivac_min,
                raven_target=raven_target,
                viking_target=viking_target,
                tank_target=tank_target,
                widow_mine_target=widow_mine_target,
                defensive_mine_target=defensive_mine_target,
                vision_mine_target=vision_mine_target,
                marauder_target=marauder_target,
                marine_target=marine_target,
                gas_min=gas_min,
                gas_max=gas_max,
                take_third=take_third,
                take_fourth=phase == TerranPhase.MIDGAME and posture in {CombatPosture.PRESSURE, CombatPosture.FINISH},
            )
            if profile.enemy_race == Race.Protoss and profile.tvp_plan == TvPPlan.SKYTOSS_PIVOT:
                demand = replace(demand, gas_min=max(demand.gas_min or 0, 5), gas_max=max(demand.gas_max or 0, 8))
            return self._apply_memory_bias(
                demand,
                opening_build=opening_build,
                active_build=active_build,
                phase=phase,
                profile=profile,
                posture=posture,
                supply_used=supply_used,
                now=now,
                townhall_count=townhall_count,
                memory_bias=memory_bias,
            )

        if active_build == TerranBuildId.MECH:
            demand = ProductionDemand(
                barracks=1,
                factories=4,
                starports=2,
                engineering_bays=1,
                armories=1,
                bunkers=1,
                factory_techlabs=2,
                factory_reactors=1,
                starport_reactors=1,
                viking_target=4 if profile.fast_air else 2,
                tank_target=8,
                gas_min=4,
                gas_max=8,
                take_third=posture != CombatPosture.HOLD_WALL,
            )
            return self._apply_memory_bias(
                demand,
                opening_build=opening_build,
                active_build=active_build,
                phase=phase,
                profile=profile,
                posture=posture,
                supply_used=supply_used,
                now=now,
                townhall_count=townhall_count,
                memory_bias=memory_bias,
            )

        if opening_build == TerranBuildId.CC_FIRST:
            demand = ProductionDemand(
                barracks=1,
                factories=1,
                starports=0,
                bunkers=1 if profile.early_pressure else 0,
                gas_min=1,
                gas_max=3,
            )
            return self._apply_memory_bias(
                demand,
                opening_build=opening_build,
                active_build=active_build,
                phase=phase,
                profile=profile,
                posture=posture,
                supply_used=supply_used,
                now=now,
                townhall_count=townhall_count,
                memory_bias=memory_bias,
            )

        demand = ProductionDemand(gas_min=2, gas_max=6)
        return self._apply_memory_bias(
            demand,
            opening_build=opening_build,
            active_build=active_build,
            phase=phase,
            profile=profile,
            posture=posture,
            supply_used=supply_used,
            now=now,
            townhall_count=townhall_count,
            memory_bias=memory_bias,
        )

    def _apply_memory_bias(
        self,
        demand: ProductionDemand,
        *,
        opening_build: TerranBuildId,
        active_build: TerranBuildId,
        phase: TerranPhase,
        profile: EnemyTechProfile,
        posture: CombatPosture,
        supply_used: int,
        now: float,
        townhall_count: int,
        memory_bias: Optional["MemoryBias"],
    ) -> ProductionDemand:
        if (
            memory_bias is None
            or memory_bias.source == "none"
            or profile.enemy_race != Race.Zerg
        ):
            return demand

        prod_bias = memory_bias.production_bias
        if not (prod_bias.safe_ground or prod_bias.safe_anti_air or prod_bias.greed_punish):
            return demand

        economic_tvz = (
            profile.tvz_plan == TvZPlan.GREEDY_HATCH
            or profile.greedy_third
            or (
                profile.enemy_expansions >= 3
                and not profile.early_pressure
                and not profile.one_base_all_in
                and not profile.ground_flood
            )
        )
        tech_unresolved = now >= 5 * 60 and (profile.unresolved_tech or profile.main_tech_stale)
        missile_turrets = demand.missile_turrets
        engineering_bays = demand.engineering_bays
        bunkers = demand.bunkers
        marine_target = demand.marine_target
        take_third = demand.take_third

        if prod_bias.safe_ground:
            if phase != TerranPhase.MIDGAME:
                bunkers = max(bunkers, 1)
            if posture == CombatPosture.HOLD_WALL or supply_used < 90:
                take_third = False
            if phase == TerranPhase.OPENING and opening_build in {
                TerranBuildId.HELLION_BANSHEE,
                TerranBuildId.TWO_ONE_ONE,
            }:
                marine_target = max(marine_target, 24)
            if active_build in {TerranBuildId.BIO, TerranBuildId.BIO_MINES} and phase != TerranPhase.OPENING:
                marine_target = max(marine_target, 96)

        if prod_bias.safe_anti_air:
            if supply_used >= 68:
                engineering_bays = max(engineering_bays, 1)
            if supply_used >= 110 and tech_unresolved:
                engineering_bays = max(engineering_bays, 2)
            if townhall_count >= 2 and supply_used >= 68:
                missile_turrets = max(missile_turrets, 2)
            if townhall_count >= 3 or profile.tvz_plan == TvZPlan.SPIRE_MUTA:
                missile_turrets = max(missile_turrets, 4)

        if prod_bias.greed_punish and economic_tvz:
            if posture not in {CombatPosture.HOLD_WALL, CombatPosture.RETREAT} and not profile.one_base_all_in and supply_used >= 60:
                take_third = True
            if not (profile.fast_air or profile.cloak_tech or profile.tvz_plan == TvZPlan.SPIRE_MUTA):
                if posture not in {CombatPosture.HOLD_WALL, CombatPosture.RETREAT}:
                    bunkers = min(bunkers, 0)
                if not prod_bias.safe_anti_air:
                    missile_turrets = 0

        return replace(
            demand,
            engineering_bays=engineering_bays,
            bunkers=bunkers,
            missile_turrets=missile_turrets,
            marine_target=marine_target,
            take_third=take_third,
        )


class CombatController:
    def evaluate(
        self,
        previous_posture: CombatPosture,
        active_build: TerranBuildId,
        opening_build: TerranBuildId,
        phase: TerranPhase,
        threat_state: ThreatState,
        profile: EnemyTechProfile,
        supply_used: int,
        frontline_units: int,
        marine_count: int,
        hellion_count: int,
        banshee_count: int,
        medivac_count: int,
        tank_count: int = 0,
        raven_count: int = 0,
        viking_count: int = 0,
        engineering_bays_ready: int = 0,
        missile_turrets_ready: int = 0,
        scan_bank_ready: bool = False,
        stim_started: bool = False,
        stim_ready: bool = False,
        attacking_units: int = 0,
        now: float = 0.0,
        memory_bias: Optional["MemoryBias"] = None,
    ) -> CombatDecision:
        harass_directive, harass_status = self._harass_decision(
            opening_build=opening_build,
            phase=phase,
            threat_state=threat_state,
            profile=profile,
            hellion_count=hellion_count,
            banshee_count=banshee_count,
        )
        safe_vs_muta = muta_safety_ready(
            profile,
            marine_count=marine_count,
            medivac_count=medivac_count,
            engineering_bays_ready=engineering_bays_ready,
            missile_turrets_ready=missile_turrets_ready,
        )
        anti_air_package_ready = (
            marine_count >= 20
            and medivac_count >= 2
            and engineering_bays_ready >= 1
            and missile_turrets_ready >= 2
        )
        force_finish = should_force_attack(threat_state, supply_used)
        if force_finish:
            return CombatDecision(
                CombatPosture.FINISH,
                True,
                True,
                "Finish with maxed army",
                harass_directive=harass_directive,
                harass_status=harass_status,
                muta_safety_ready=safe_vs_muta,
            )

        if threat_state == ThreatState.EMERGENCY:
            return CombatDecision(
                CombatPosture.HOLD_WALL,
                False,
                False,
                "Stabilize emergency defense",
                harass_directive=HarassDirective.RETREAT_HOME,
                harass_status="Recall hellions and banshees",
                muta_safety_ready=safe_vs_muta,
            )

        if previous_posture == CombatPosture.PRESSURE and (threat_state == ThreatState.DEFENSIVE and frontline_units < 14):
            return CombatDecision(
                CombatPosture.RETREAT,
                False,
                False,
                "Retreat and reinforce",
                harass_directive=HarassDirective.RETREAT_HOME,
                harass_status="Retreat harassment units home",
                muta_safety_ready=safe_vs_muta,
            )

        if attacking_units > 0 and previous_posture in {CombatPosture.MOVE_OUT, CombatPosture.PRESSURE, CombatPosture.FINISH}:
            return CombatDecision(
                CombatPosture.PRESSURE,
                True,
                False,
                "Pressure active on the map",
                harass_directive=harass_directive,
                harass_status=harass_status,
                muta_safety_ready=safe_vs_muta,
            )

        if is_bio_style_build(active_build):
            if profile.enemy_race == Race.Protoss:
                detection_ready = tvp_detection_ready(
                    profile,
                    raven_count=raven_count,
                    engineering_bays_ready=engineering_bays_ready,
                    missile_turrets_ready=missile_turrets_ready,
                    scan_bank_ready=scan_bank_ready,
                )
                if profile.tvp_plan in {TvPPlan.PROXY_GATEWAY, TvPPlan.ONE_BASE_BLINK} and (
                    tank_count < 1 or medivac_count < 1 or frontline_units < 16 or threat_state != ThreatState.ECONOMIC
                ):
                    return CombatDecision(
                        CombatPosture.STABILIZE if phase != TerranPhase.OPENING else CombatPosture.HOLD_WALL,
                        False,
                        False,
                        "Hold proxy/blink pressure at home",
                        harass_directive=harass_directive,
                        harass_status=harass_status,
                        muta_safety_ready=safe_vs_muta,
                    )

                if (
                    profile.tvp_plan in {TvPPlan.DARK_TEMPLAR, TvPPlan.ORACLE_OPENING}
                    or (profile.unresolved_tech and now >= 4 * 60)
                ) and not detection_ready:
                    return CombatDecision(
                        CombatPosture.STABILIZE,
                        False,
                        False,
                        "Wait for Protoss detection safety",
                        harass_directive=harass_directive,
                        harass_status=harass_status,
                        muta_safety_ready=safe_vs_muta,
                    )

                if profile.tvp_plan == TvPPlan.DARK_TEMPLAR and raven_count < 1 and missile_turrets_ready < 4:
                    return CombatDecision(
                        CombatPosture.STABILIZE,
                        False,
                        False,
                        "Finish DT turret shell before moving out",
                        harass_directive=harass_directive,
                        harass_status=harass_status,
                        muta_safety_ready=safe_vs_muta,
                    )

                if profile.tvp_plan == TvPPlan.SKYTOSS_PIVOT and (
                    engineering_bays_ready < 2
                    or missile_turrets_ready < 4
                    or viking_count < 6
                    or frontline_units < 24
                ):
                    return CombatDecision(
                        CombatPosture.STABILIZE,
                        False,
                        False,
                        "Prepare anti-skytoss bio-mine timing",
                        harass_directive=harass_directive,
                        harass_status=harass_status,
                        muta_safety_ready=safe_vs_muta,
                    )

                if threat_state == ThreatState.DEFENSIVE and frontline_units < 16:
                    return CombatDecision(
                        CombatPosture.STABILIZE,
                        False,
                        False,
                        "Stabilize TvP defense",
                        harass_directive=harass_directive,
                        harass_status=harass_status,
                        muta_safety_ready=safe_vs_muta,
                    )

                if (
                    profile.tvp_plan == TvPPlan.FAST_THIRD
                    and stim_started
                    and medivac_count >= 2
                    and frontline_units >= 18
                    and detection_ready
                ):
                    return CombatDecision(
                        CombatPosture.MOVE_OUT,
                        True,
                        False,
                        "Punish fast Protoss third",
                        harass_directive=harass_directive,
                        harass_status=harass_status,
                        muta_safety_ready=safe_vs_muta,
                    )

                if (
                    stim_ready
                    and medivac_count >= 2
                    and frontline_units >= 20
                    and detection_ready
                    and profile.tvp_plan in {TvPPlan.ROBO_MACRO, TvPPlan.FAST_THIRD, TvPPlan.UNKNOWN}
                    and not profile.one_base_all_in
                ):
                    return CombatDecision(
                        CombatPosture.MOVE_OUT,
                        True,
                        False,
                        "Post-stim TvP pressure",
                        harass_directive=harass_directive,
                        harass_status=harass_status,
                        muta_safety_ready=safe_vs_muta,
                    )

                if (
                    stim_started
                    and medivac_count >= 2
                    and frontline_units >= 18
                    and detection_ready
                    and profile.tvp_plan in {TvPPlan.ROBO_MACRO, TvPPlan.FAST_THIRD}
                ):
                    return CombatDecision(
                        CombatPosture.MOVE_OUT,
                        True,
                        False,
                        "Move out with Protoss tech stabilized",
                        harass_directive=harass_directive,
                        harass_status=harass_status,
                        muta_safety_ready=safe_vs_muta,
                    )

                return CombatDecision(
                    CombatPosture.STABILIZE if phase != TerranPhase.OPENING else CombatPosture.HOLD_WALL,
                    False,
                    False,
                    "Wait for Protoss tech and safety",
                    harass_directive=harass_directive,
                    harass_status=harass_status,
                    muta_safety_ready=safe_vs_muta,
                )

            tvz_memory = (
                memory_bias is not None
                and memory_bias.source != "none"
                and profile.enemy_race == Race.Zerg
            )
            combat_bias = memory_bias.combat_bias if tvz_memory else None
            prod_bias = memory_bias.production_bias if tvz_memory else None
            delay_move_out = bool(combat_bias and combat_bias.delay_move_out)
            prefer_counterpush = bool(combat_bias and combat_bias.prefer_counterpush)
            unresolved_air_memory = (
                bool(prod_bias and prod_bias.safe_anti_air)
                and now >= 5 * 60
                and (profile.main_tech_stale or profile.unresolved_tech)
            )
            recent_hold = profile.early_pressure or any(
                evidence.kind
                in {
                    ThreatEvidenceKind.EARLY_PRESSURE,
                    ThreatEvidenceKind.POOL_FIRST,
                    ThreatEvidenceKind.LING_FLOOD,
                    ThreatEvidenceKind.ROACH_BUST,
                }
                for evidence in profile.evidence
            )
            if muta_safety_required(profile) and not safe_vs_muta and supply_used < 185:
                return CombatDecision(
                    CombatPosture.STABILIZE,
                    False,
                    False,
                    "Wait for muta safety package",
                    harass_directive=harass_directive,
                    harass_status=harass_status,
                    muta_safety_ready=safe_vs_muta,
                )

            if unresolved_air_memory and not anti_air_package_ready and supply_used < 185:
                return CombatDecision(
                    CombatPosture.STABILIZE,
                    False,
                    False,
                    "Delay move-out until Zerg tech resolves",
                    harass_directive=harass_directive,
                    harass_status=harass_status,
                    muta_safety_ready=safe_vs_muta,
                )

            if threat_state == ThreatState.DEFENSIVE and frontline_units < 16:
                return CombatDecision(
                    CombatPosture.STABILIZE,
                    False,
                    False,
                    "Stabilize before counterpush",
                    harass_directive=harass_directive,
                    harass_status=harass_status,
                    muta_safety_ready=safe_vs_muta,
                )

            if (
                opening_build == TerranBuildId.TWO_ONE_ONE
                and medivac_count >= 2
                and frontline_units >= (16 if delay_move_out else 14)
                and phase != TerranPhase.OPENING
                and (not delay_move_out or stim_started or profile.early_pressure)
            ):
                return CombatDecision(
                    CombatPosture.MOVE_OUT,
                    True,
                    False,
                    "2-1-1 medivac timing",
                    harass_directive=harass_directive,
                    harass_status=harass_status,
                    muta_safety_ready=safe_vs_muta,
                )

            if (
                opening_build == TerranBuildId.HELLION_BANSHEE
                and phase != TerranPhase.OPENING
                and medivac_count >= 2
                and frontline_units >= (20 if delay_move_out else 18)
                and banshee_count >= 1
            ):
                return CombatDecision(
                    CombatPosture.MOVE_OUT,
                    True,
                    False,
                    "Hellion-Banshee into bio timing",
                    harass_directive=harass_directive,
                    harass_status=harass_status,
                    muta_safety_ready=safe_vs_muta,
                )

            if (
                prefer_counterpush
                and threat_state == ThreatState.ECONOMIC
                and recent_hold
                and phase != TerranPhase.OPENING
                and medivac_count >= 2
                and frontline_units >= 18
            ):
                return CombatDecision(
                    CombatPosture.MOVE_OUT,
                    True,
                    False,
                    "Counterpush after hold",
                    harass_directive=harass_directive,
                    harass_status=harass_status,
                    muta_safety_ready=safe_vs_muta,
                )

            if profile.early_pressure and medivac_count >= 2 and frontline_units >= 18 and phase != TerranPhase.OPENING:
                return CombatDecision(
                    CombatPosture.MOVE_OUT,
                    True,
                    False,
                    "Counterpush after hold",
                    harass_directive=harass_directive,
                    harass_status=harass_status,
                    muta_safety_ready=safe_vs_muta,
                )

            if stim_ready and medivac_count >= 2 and frontline_units >= (22 if delay_move_out else 20):
                return CombatDecision(
                    CombatPosture.MOVE_OUT,
                    True,
                    False,
                    "Post-stim bio pressure",
                    harass_directive=harass_directive,
                    harass_status=harass_status,
                    muta_safety_ready=safe_vs_muta,
                )

            if (
                not delay_move_out
                and stim_started
                and medivac_count >= 2
                and frontline_units >= 18
                and supply_used >= 90
            ):
                return CombatDecision(
                    CombatPosture.MOVE_OUT,
                    True,
                    False,
                    "Move out with stim on the way",
                    harass_directive=harass_directive,
                    harass_status=harass_status,
                    muta_safety_ready=safe_vs_muta,
                )

            return CombatDecision(
                CombatPosture.STABILIZE if phase != TerranPhase.OPENING else CombatPosture.HOLD_WALL,
                False,
                False,
                "Wait for medivacs and stim timing",
                harass_directive=harass_directive,
                harass_status=harass_status,
                muta_safety_ready=safe_vs_muta,
            )

        if active_build == TerranBuildId.MECH:
            if frontline_units >= 10 and phase != TerranPhase.OPENING:
                return CombatDecision(
                    CombatPosture.MOVE_OUT,
                    True,
                    False,
                    "Mech power spike",
                    harass_directive=harass_directive,
                    harass_status=harass_status,
                    muta_safety_ready=safe_vs_muta,
                )
            return CombatDecision(
                CombatPosture.STABILIZE,
                False,
                False,
                "Wait for critical mech mass",
                harass_directive=harass_directive,
                harass_status=harass_status,
                muta_safety_ready=safe_vs_muta,
            )

        return CombatDecision(
            CombatPosture.STABILIZE,
            False,
            False,
            "Hold position",
            harass_directive=harass_directive,
            harass_status=harass_status,
            muta_safety_ready=safe_vs_muta,
        )

    def _harass_decision(
        self,
        opening_build: TerranBuildId,
        phase: TerranPhase,
        threat_state: ThreatState,
        profile: EnemyTechProfile,
        hellion_count: int,
        banshee_count: int,
    ) -> Tuple[HarassDirective, str]:
        if opening_build != TerranBuildId.HELLION_BANSHEE or profile.enemy_race != Race.Zerg:
            return HarassDirective.NONE, "No dedicated harass plan"

        if threat_state == ThreatState.EMERGENCY or profile.one_base_all_in:
            return HarassDirective.RETREAT_HOME, "Retreat home against all-in pressure"

        if profile.tvz_plan in {TvZPlan.LING_FLOOD, TvZPlan.ROACH_BUST}:
            return HarassDirective.RETREAT_HOME, "Recall harass units for ground defense"

        if profile.tvz_plan == TvZPlan.SPIRE_MUTA or profile.fast_air:
            return HarassDirective.RETREAT_HOME, "Recall harass units for anti-air defense"

        if phase == TerranPhase.MIDGAME and banshee_count == 0 and hellion_count == 0:
            return HarassDirective.NONE, "Harassment cycle complete"

        if profile.enemy_expansions >= 3 and hellion_count >= 2:
            return HarassDirective.DENY_THIRD, "Deny the Zerg third with hellions"

        if banshee_count >= 1:
            return HarassDirective.PICK_OFF_DRONES, "Scout the main and pick off drones"

        if hellion_count >= 2:
            return HarassDirective.CLEAR_OVERLORDS, "Clear overlords and check creep edges"

        return HarassDirective.NONE, "Wait for hellions or banshees"


class DropController:
    COOLDOWN_SECONDS = 45.0
    FRESHNESS_WINDOW = 40.0
    ACTIVE_PHASES = {
        DropPhase.STAGE,
        DropPhase.LOAD,
        DropPhase.LAUNCH,
        DropPhase.UNLOAD,
        DropPhase.HARASS,
        DropPhase.PICKUP,
        DropPhase.RETURN,
        DropPhase.RELEASE,
    }

    def evaluate(
        self,
        *,
        current_mission: DropMission,
        enemy_race: Optional[Race],
        active_build: TerranBuildId,
        phase: TerranPhase,
        threat_state: ThreatState,
        combat_posture: CombatPosture,
        profile: EnemyTechProfile,
        now: float,
        total_marines: int,
        frontline_units: int,
        free_marines: int,
        ready_medivacs: int,
        home_under_attack: bool,
        muta_safety_ready: bool,
        main_staleness: float,
        third_staleness: float,
        outer_staleness: float,
        attacking_units: int,
        memory_bias: Optional["MemoryBias"] = None,
    ) -> DropMission:
        feature_enabled = (
            enemy_race == Race.Zerg
            and is_bio_style_build(active_build)
            and phase != TerranPhase.OPENING
        )
        target = self._choose_target(profile, combat_posture, main_staleness, third_staleness, outer_staleness)
        refresh_required = target != DropTargetKind.NONE and self._target_staleness(
            target, main_staleness, third_staleness, outer_staleness
        ) > self.FRESHNESS_WINDOW

        if not feature_enabled:
            if current_mission.phase in self.ACTIVE_PHASES:
                return self._recall(current_mission, now, "Recall drop outside TvZ bio window")
            return DropMission(
                directive=DropDirective.NONE,
                phase=DropPhase.NONE,
                target=DropTargetKind.NONE,
                status="Drop disabled outside TvZ bio",
                enabled=False,
                cooldown_until=max(current_mission.cooldown_until, 0.0),
                cargo_size=current_mission.cargo_size,
            )

        if current_mission.cooldown_until > now and current_mission.phase == DropPhase.NONE:
            return DropMission(
                directive=DropDirective.NONE,
                phase=DropPhase.NONE,
                target=current_mission.target,
                status=f"Drop cooldown {int(current_mission.cooldown_until - now)}s",
                enabled=True,
                cooldown_until=current_mission.cooldown_until,
                cargo_size=current_mission.cargo_size,
            )

        block_reason = self._blocked_reason(
            threat_state=threat_state,
            combat_posture=combat_posture,
            profile=profile,
            total_marines=total_marines,
            frontline_units=frontline_units,
            free_marines=free_marines,
            ready_medivacs=ready_medivacs,
            home_under_attack=home_under_attack,
            muta_safety_ready=muta_safety_ready,
            current_mission=current_mission,
            now=now,
            attacking_units=attacking_units,
            memory_bias=memory_bias,
        )

        if current_mission.phase in self.ACTIVE_PHASES:
            if block_reason is not None:
                return self._recall(current_mission, now, block_reason)
            target = current_mission.target if current_mission.target != DropTargetKind.NONE else target
            refresh_required = target != DropTargetKind.NONE and self._target_staleness(
                target, main_staleness, third_staleness, outer_staleness
            ) > self.FRESHNESS_WINDOW
            status = current_mission.status
            if refresh_required and current_mission.phase in {DropPhase.STAGE, DropPhase.LOAD}:
                status = f"Refresh {drop_target_label(target)} before launch"
            return DropMission(
                directive=DropDirective.CONTINUE,
                phase=current_mission.phase,
                target=target,
                status=status,
                enabled=True,
                cooldown_until=current_mission.cooldown_until,
                cargo_size=current_mission.cargo_size,
                refresh_required=refresh_required,
            )

        if block_reason is not None:
            return DropMission(
                directive=DropDirective.NONE,
                phase=DropPhase.NONE,
                target=target,
                status=block_reason,
                enabled=True,
                cooldown_until=max(current_mission.cooldown_until, 0.0),
                cargo_size=0,
                refresh_required=refresh_required,
            )

        if target == DropTargetKind.NONE:
            return DropMission(
                directive=DropDirective.NONE,
                phase=DropPhase.NONE,
                target=DropTargetKind.NONE,
                status="No safe TvZ drop target",
                enabled=True,
                cooldown_until=max(current_mission.cooldown_until, 0.0),
                cargo_size=0,
            )

        if refresh_required:
            return DropMission(
                directive=DropDirective.NONE,
                phase=DropPhase.NONE,
                target=target,
                status=f"Refresh {drop_target_label(target)} before drop",
                enabled=True,
                cooldown_until=max(current_mission.cooldown_until, 0.0),
                cargo_size=0,
                refresh_required=True,
            )

        return DropMission(
            directive=DropDirective.START,
            phase=DropPhase.STAGE,
            target=target,
            status=f"Stage drop toward {drop_target_label(target)}",
            enabled=True,
            cooldown_until=max(current_mission.cooldown_until, 0.0),
            cargo_size=8,
        )

    def _blocked_reason(
        self,
        *,
        threat_state: ThreatState,
        combat_posture: CombatPosture,
        profile: EnemyTechProfile,
        total_marines: int,
        frontline_units: int,
        free_marines: int,
        ready_medivacs: int,
        home_under_attack: bool,
        muta_safety_ready: bool,
        current_mission: DropMission,
        now: float,
        attacking_units: int,
        memory_bias: Optional["MemoryBias"],
    ) -> Optional[str]:
        tvz_memory = (
            memory_bias is not None
            and memory_bias.source != "none"
            and profile.enemy_race == Race.Zerg
        )
        prod_bias = memory_bias.production_bias if tvz_memory else None
        combat_bias = memory_bias.combat_bias if tvz_memory else None
        if threat_state == ThreatState.EMERGENCY:
            return "Drop blocked by emergency defense"
        if combat_posture in {CombatPosture.HOLD_WALL, CombatPosture.RETREAT}:
            return f"Drop blocked during {combat_posture.value}"
        if combat_posture not in {CombatPosture.STABILIZE, CombatPosture.MOVE_OUT, CombatPosture.PRESSURE}:
            return f"Drop blocked during {combat_posture.value}"
        if home_under_attack:
            return "Drop blocked while home base is under attack"
        if (
            prod_bias is not None
            and prod_bias.safe_anti_air
            and now >= 5 * 60
            and (profile.main_tech_stale or profile.unresolved_tech)
            and not muta_safety_ready
        ):
            return "Drop blocked by anti-air memory until Zerg tech resolves"
        if muta_safety_required(profile) and not muta_safety_ready:
            return "Drop blocked until muta safety is ready"
        if ready_medivacs < 1:
            return "Drop blocked by missing ready medivac"
        if (
            combat_posture in {CombatPosture.MOVE_OUT, CombatPosture.PRESSURE}
            and ready_medivacs < 2
            and not (
                combat_bias is not None
                and combat_bias.drop_aggressive
                and combat_posture == CombatPosture.MOVE_OUT
                and attacking_units == 0
            )
        ):
            return "Drop blocked to keep medivac support with the main army"
        if free_marines < 8:
            return "Drop blocked by missing 8 free marines"
        main_army_floor = drop_main_army_floor(combat_posture, attacking_units)
        if combat_bias is not None and combat_bias.drop_aggressive and combat_posture in {
            CombatPosture.STABILIZE,
            CombatPosture.MOVE_OUT,
        }:
            main_army_floor = max(10, main_army_floor - 2)
        if frontline_units - 8 < main_army_floor:
            return f"Drop blocked to keep {main_army_floor} bio units with the main army"
        if current_mission.cooldown_until > now and current_mission.phase == DropPhase.NONE:
            return f"Drop cooldown {int(current_mission.cooldown_until - now)}s"
        return None

    def _recall(self, mission: DropMission, now: float, status: str) -> DropMission:
        return DropMission(
            directive=DropDirective.RECALL,
            phase=mission.phase if mission.phase in self.ACTIVE_PHASES else DropPhase.RETURN,
            target=mission.target,
            status=status,
            enabled=True,
            cooldown_until=max(mission.cooldown_until, now + self.COOLDOWN_SECONDS),
            cargo_size=mission.cargo_size,
            refresh_required=mission.refresh_required,
        )

    def _choose_target(
        self,
        profile: EnemyTechProfile,
        combat_posture: CombatPosture,
        main_staleness: float,
        third_staleness: float,
        outer_staleness: float,
    ) -> DropTargetKind:
        if profile.enemy_race != Race.Zerg:
            return DropTargetKind.NONE
        if profile.enemy_expansions >= 3 and third_staleness <= self.FRESHNESS_WINDOW:
            return DropTargetKind.THIRD_MINERAL
        if profile.enemy_expansions >= 4:
            return DropTargetKind.OUTER_EXPANSION
        if profile.enemy_expansions >= 3:
            return DropTargetKind.THIRD_MINERAL
        if profile.main_tech_stale or combat_posture == CombatPosture.PRESSURE:
            return DropTargetKind.MAIN_MINERAL
        if main_staleness <= self.FRESHNESS_WINDOW:
            return DropTargetKind.MAIN_MINERAL
        return DropTargetKind.NONE

    def _target_staleness(
        self,
        target: DropTargetKind,
        main_staleness: float,
        third_staleness: float,
        outer_staleness: float,
    ) -> float:
        if target == DropTargetKind.THIRD_MINERAL:
            return third_staleness
        if target == DropTargetKind.OUTER_EXPANSION:
            return outer_staleness
        if target == DropTargetKind.MAIN_MINERAL:
            return main_staleness
        return 999.0


def evidence_summary(evidence: Iterable[ThreatEvidence]) -> str:
    visible = [item.detail for item in evidence if item.detail]
    if not visible:
        return "No confirmed scout"
    return visible[-1]
