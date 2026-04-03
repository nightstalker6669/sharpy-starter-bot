from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional, Protocol

from sc2.data import Race, Result
from sc2.ids.unit_typeid import UnitTypeId
from sharpy.managers import ManagerBase
from sharpy.managers.core import ZoneManager

from terranbot.strategy import EnemyTechProfile, TerranBuildId, TvZPlan, build_label

MEMORY_ROOT = Path("data") / "terran_memory"
OPPONENTS_DIR = "opponents"
MATCHUPS_DIR = "matchups"
MAX_RELEVANT_GAMES = 12
RECENCY_DECAY = 0.7
OPPONENT_MIN_GAMES = 3
MATCHUP_MIN_GAMES = 6


def race_key(enemy_race: Optional[Race]) -> str:
    if enemy_race is None:
        return "unknown"
    return enemy_race.name.lower()


def sanitize_key(value: str) -> str:
    if not value:
        return "unknown"
    return re.sub(r'[<>:"/\\|?*]+', "_", value)


def result_to_int(game_result: Result) -> int:
    if game_result == Result.Victory:
        return 1
    if game_result == Result.Defeat:
        return -1
    return 0


def build_from_value(value: str) -> Optional[TerranBuildId]:
    if not value:
        return None
    for build_id in TerranBuildId:
        if build_id.value == value:
            return build_id
    return None


@dataclass(frozen=True)
class ScoutBias:
    tech_path_early: bool = False
    greed_watch: bool = False
    pressure_watch: bool = False
    scan_bank_early: bool = False
    reason: str = "default"

    def label(self) -> str:
        labels: list[str] = []
        if self.tech_path_early:
            labels.append("tech")
        if self.greed_watch:
            labels.append("greed")
        if self.pressure_watch:
            labels.append("pressure")
        return "+".join(labels) if labels else "default"


@dataclass(frozen=True)
class ProductionBias:
    safe_ground: bool = False
    safe_anti_air: bool = False
    greed_punish: bool = False
    reason: str = "default"

    def label(self) -> str:
        labels: list[str] = []
        if self.safe_ground:
            labels.append("ground")
        if self.safe_anti_air:
            labels.append("anti_air")
        if self.greed_punish:
            labels.append("punish")
        return "+".join(labels) if labels else "default"


@dataclass(frozen=True)
class CombatBias:
    delay_move_out: bool = False
    prefer_counterpush: bool = False
    drop_aggressive: bool = False
    reason: str = "default"

    def label(self) -> str:
        labels: list[str] = []
        if self.delay_move_out:
            labels.append("delay")
        if self.prefer_counterpush:
            labels.append("counter")
        if self.drop_aggressive:
            labels.append("drop")
        return "+".join(labels) if labels else "default"


@dataclass(frozen=True)
class MemoryBias:
    source: str = "none"
    confidence: float = 0.0
    opening_override: Optional[TerranBuildId] = None
    opening_reason: str = "default"
    scout_bias: ScoutBias = field(default_factory=ScoutBias)
    production_bias: ProductionBias = field(default_factory=ProductionBias)
    combat_bias: CombatBias = field(default_factory=CombatBias)

    @property
    def opening_label(self) -> str:
        if self.opening_override is None:
            return "default"
        return build_label(self.opening_override)

    @property
    def production_label(self) -> str:
        return self.production_bias.label()

    @property
    def combat_label(self) -> str:
        return self.combat_bias.label()


@dataclass(frozen=True)
class MemoryGameRecord:
    timestamp: str
    enemy_race: str
    result: int
    opener_used: str
    final_active_build: str
    enemy_plan_family: str
    early_pressure: bool = False
    proxy: bool = False
    greed: bool = False
    air_tech: bool = False
    muta: bool = False
    hidden_base: bool = False
    cloak: bool = False
    first_attack_time: Optional[float] = None
    duration: Optional[float] = None

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "enemy_race": self.enemy_race,
            "result": self.result,
            "opener_used": self.opener_used,
            "final_active_build": self.final_active_build,
            "enemy_plan_family": self.enemy_plan_family,
            "early_pressure": self.early_pressure,
            "proxy": self.proxy,
            "greed": self.greed,
            "air_tech": self.air_tech,
            "muta": self.muta,
            "hidden_base": self.hidden_base,
            "cloak": self.cloak,
            "first_attack_time": self.first_attack_time,
            "duration": self.duration,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MemoryGameRecord":
        return cls(
            timestamp=data.get("timestamp", ""),
            enemy_race=data.get("enemy_race", "unknown"),
            result=int(data.get("result", 0)),
            opener_used=data.get("opener_used", ""),
            final_active_build=data.get("final_active_build", ""),
            enemy_plan_family=data.get("enemy_plan_family", "unknown"),
            early_pressure=bool(data.get("early_pressure", False)),
            proxy=bool(data.get("proxy", False)),
            greed=bool(data.get("greed", False)),
            air_tech=bool(data.get("air_tech", False)),
            muta=bool(data.get("muta", False)),
            hidden_base=bool(data.get("hidden_base", False)),
            cloak=bool(data.get("cloak", False)),
            first_attack_time=data.get("first_attack_time"),
            duration=data.get("duration"),
        )


@dataclass(frozen=True)
class MemorySummary:
    relevant_games: int = 0
    weighted_early_pressure_rate: float = 0.0
    weighted_proxy_rate: float = 0.0
    weighted_greed_rate: float = 0.0
    weighted_air_tech_rate: float = 0.0
    weighted_muta_rate: float = 0.0
    weighted_hidden_base_rate: float = 0.0
    weighted_cloak_rate: float = 0.0
    weighted_pressure_proxy_cloak_rate: float = 0.0
    opening_win_rates: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "relevant_games": self.relevant_games,
            "weighted_early_pressure_rate": self.weighted_early_pressure_rate,
            "weighted_proxy_rate": self.weighted_proxy_rate,
            "weighted_greed_rate": self.weighted_greed_rate,
            "weighted_air_tech_rate": self.weighted_air_tech_rate,
            "weighted_muta_rate": self.weighted_muta_rate,
            "weighted_hidden_base_rate": self.weighted_hidden_base_rate,
            "weighted_cloak_rate": self.weighted_cloak_rate,
            "weighted_pressure_proxy_cloak_rate": self.weighted_pressure_proxy_cloak_rate,
            "opening_win_rates": dict(sorted(self.opening_win_rates.items())),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MemorySummary":
        return cls(
            relevant_games=int(data.get("relevant_games", 0)),
            weighted_early_pressure_rate=float(data.get("weighted_early_pressure_rate", 0.0)),
            weighted_proxy_rate=float(data.get("weighted_proxy_rate", 0.0)),
            weighted_greed_rate=float(data.get("weighted_greed_rate", 0.0)),
            weighted_air_tech_rate=float(data.get("weighted_air_tech_rate", 0.0)),
            weighted_muta_rate=float(data.get("weighted_muta_rate", 0.0)),
            weighted_hidden_base_rate=float(data.get("weighted_hidden_base_rate", 0.0)),
            weighted_cloak_rate=float(data.get("weighted_cloak_rate", 0.0)),
            weighted_pressure_proxy_cloak_rate=float(data.get("weighted_pressure_proxy_cloak_rate", 0.0)),
            opening_win_rates={str(key): float(value) for key, value in data.get("opening_win_rates", {}).items()},
        )


@dataclass
class OpponentMemorySnapshot:
    enemy_id: str
    games: list[MemoryGameRecord] = field(default_factory=list)
    summaries: Dict[str, MemorySummary] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "enemy_id": self.enemy_id,
            "games": [record.to_dict() for record in self.games],
            "summaries": {key: summary.to_dict() for key, summary in sorted(self.summaries.items())},
        }

    @classmethod
    def from_dict(cls, data: dict, enemy_id: str) -> "OpponentMemorySnapshot":
        snapshot = cls(
            enemy_id=data.get("enemy_id", enemy_id),
            games=[MemoryGameRecord.from_dict(item) for item in data.get("games", [])],
            summaries={
                str(key): MemorySummary.from_dict(value)
                for key, value in data.get("summaries", {}).items()
            },
        )
        if not snapshot.summaries:
            snapshot.recompute_summaries()
        return snapshot

    def summary_for(self, enemy_race_key: str) -> MemorySummary:
        return self.summaries.get(enemy_race_key, MemorySummary())

    def recompute_summaries(self):
        race_keys = {record.enemy_race for record in self.games}
        self.summaries = {key: summarize_records(self.games, key) for key in sorted(race_keys)}


@dataclass
class MatchupMemorySnapshot:
    enemy_race: str
    games: list[MemoryGameRecord] = field(default_factory=list)
    summary: MemorySummary = field(default_factory=MemorySummary)

    def to_dict(self) -> dict:
        return {
            "enemy_race": self.enemy_race,
            "games": [record.to_dict() for record in self.games],
            "summary": self.summary.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict, enemy_race: str) -> "MatchupMemorySnapshot":
        snapshot = cls(
            enemy_race=data.get("enemy_race", enemy_race),
            games=[MemoryGameRecord.from_dict(item) for item in data.get("games", [])],
            summary=MemorySummary.from_dict(data.get("summary", {})),
        )
        if snapshot.summary.relevant_games == 0 and snapshot.games:
            snapshot.recompute_summary()
        return snapshot

    def recompute_summary(self):
        self.summary = summarize_records(self.games, self.enemy_race)


@dataclass
class CurrentGameObservation:
    early_pressure: bool = False
    proxy: bool = False
    greed: bool = False
    air_tech: bool = False
    muta: bool = False
    hidden_base: bool = False
    cloak: bool = False
    first_attack_time: Optional[float] = None


class StrategyAdvisor(Protocol):
    def compute_bias(
        self,
        enemy_race: Optional[Race],
        opponent_snapshot: OpponentMemorySnapshot,
        matchup_snapshot: MatchupMemorySnapshot,
    ) -> MemoryBias:
        ...


def summarize_records(records: list[MemoryGameRecord], enemy_race_filter: Optional[str]) -> MemorySummary:
    if enemy_race_filter is None:
        relevant = list(records)
    else:
        relevant = [record for record in records if record.enemy_race == enemy_race_filter]

    relevant = relevant[-MAX_RELEVANT_GAMES:]
    if not relevant:
        return MemorySummary()

    weighted = list(reversed(relevant))
    total_weight = 0.0
    early_pressure = 0.0
    proxy = 0.0
    greed = 0.0
    air_tech = 0.0
    muta = 0.0
    hidden_base = 0.0
    cloak = 0.0
    pressure_proxy_cloak = 0.0
    opener_weights: Dict[str, float] = {}
    opener_wins: Dict[str, float] = {}

    for index, record in enumerate(weighted):
        weight = RECENCY_DECAY ** index
        total_weight += weight
        early_pressure += weight * float(record.early_pressure)
        proxy += weight * float(record.proxy)
        greed += weight * float(record.greed)
        air_tech += weight * float(record.air_tech)
        muta += weight * float(record.muta)
        hidden_base += weight * float(record.hidden_base)
        cloak += weight * float(record.cloak)
        pressure_proxy_cloak += weight * float(record.early_pressure or record.proxy or record.cloak)
        opener_weights[record.opener_used] = opener_weights.get(record.opener_used, 0.0) + weight
        if record.result > 0:
            opener_wins[record.opener_used] = opener_wins.get(record.opener_used, 0.0) + weight

    opening_win_rates = {
        opener: round(opener_wins.get(opener, 0.0) / weight, 4)
        for opener, weight in opener_weights.items()
        if weight > 0
    }
    return MemorySummary(
        relevant_games=len(relevant),
        weighted_early_pressure_rate=round(early_pressure / total_weight, 4),
        weighted_proxy_rate=round(proxy / total_weight, 4),
        weighted_greed_rate=round(greed / total_weight, 4),
        weighted_air_tech_rate=round(air_tech / total_weight, 4),
        weighted_muta_rate=round(muta / total_weight, 4),
        weighted_hidden_base_rate=round(hidden_base / total_weight, 4),
        weighted_cloak_rate=round(cloak / total_weight, 4),
        weighted_pressure_proxy_cloak_rate=round(pressure_proxy_cloak / total_weight, 4),
        opening_win_rates=opening_win_rates,
    )


def _read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)


def load_opponent_snapshot(root: Path, opponent_id: str) -> OpponentMemorySnapshot:
    path = root / OPPONENTS_DIR / f"{sanitize_key(opponent_id)}.json"
    if not path.is_file():
        return OpponentMemorySnapshot(enemy_id=opponent_id)
    try:
        return OpponentMemorySnapshot.from_dict(_read_json(path), opponent_id)
    except Exception:
        return OpponentMemorySnapshot(enemy_id=opponent_id)


def write_opponent_snapshot(root: Path, snapshot: OpponentMemorySnapshot):
    snapshot.recompute_summaries()
    path = root / OPPONENTS_DIR / f"{sanitize_key(snapshot.enemy_id)}.json"
    _write_json(path, snapshot.to_dict())


def load_matchup_snapshot(root: Path, enemy_race: str) -> MatchupMemorySnapshot:
    path = root / MATCHUPS_DIR / f"{sanitize_key(enemy_race)}.json"
    if not path.is_file():
        return MatchupMemorySnapshot(enemy_race=enemy_race)
    try:
        return MatchupMemorySnapshot.from_dict(_read_json(path), enemy_race)
    except Exception:
        return MatchupMemorySnapshot(enemy_race=enemy_race)


def write_matchup_snapshot(root: Path, snapshot: MatchupMemorySnapshot):
    snapshot.recompute_summary()
    path = root / MATCHUPS_DIR / f"{sanitize_key(snapshot.enemy_race)}.json"
    _write_json(path, snapshot.to_dict())


class HeuristicMemoryPolicy:
    def compute_bias(
        self,
        enemy_race: Optional[Race],
        opponent_snapshot: OpponentMemorySnapshot,
        matchup_snapshot: MatchupMemorySnapshot,
    ) -> MemoryBias:
        enemy_race_key = race_key(enemy_race)
        opponent_summary = opponent_snapshot.summary_for(enemy_race_key)
        matchup_summary = matchup_snapshot.summary if matchup_snapshot.enemy_race == enemy_race_key else MemorySummary()

        source = "none"
        summary = MemorySummary()
        if opponent_summary.relevant_games >= OPPONENT_MIN_GAMES:
            source = "opponent"
            summary = opponent_summary
        elif matchup_summary.relevant_games >= MATCHUP_MIN_GAMES:
            source = "matchup"
            summary = matchup_summary
        else:
            return MemoryBias()

        confidence = round(min(1.0, summary.relevant_games / float(MAX_RELEVANT_GAMES)), 2)
        opening_override: Optional[TerranBuildId] = None
        opening_reason = "default"

        if enemy_race == Race.Zerg and summary.weighted_early_pressure_rate >= 0.45:
            opening_override = TerranBuildId.TWO_ONE_ONE
            opening_reason = f"{source} rush rate {summary.weighted_early_pressure_rate:.2f}"
        elif enemy_race in {Race.Protoss, Race.Terran} and summary.weighted_pressure_proxy_cloak_rate >= 0.45:
            opening_override = TerranBuildId.BIO
            opening_reason = f"{source} safe-bio rate {summary.weighted_pressure_proxy_cloak_rate:.2f}"

        production_bias = ProductionBias()
        combat_bias = CombatBias()
        if enemy_race == Race.Zerg:
            safe_ground = summary.weighted_early_pressure_rate >= 0.45
            safe_anti_air = summary.weighted_muta_rate >= 0.35 or summary.weighted_air_tech_rate >= 0.35
            greed_punish = summary.weighted_greed_rate >= 0.45 and summary.weighted_early_pressure_rate < 0.35
            production_bias = ProductionBias(
                safe_ground=safe_ground,
                safe_anti_air=safe_anti_air,
                greed_punish=greed_punish,
                reason=(
                    f"{source} prod rush={summary.weighted_early_pressure_rate:.2f} "
                    f"air={summary.weighted_air_tech_rate:.2f} muta={summary.weighted_muta_rate:.2f} "
                    f"greed={summary.weighted_greed_rate:.2f}"
                ),
            )
            combat_bias = CombatBias(
                delay_move_out=safe_ground or safe_anti_air,
                prefer_counterpush=greed_punish,
                drop_aggressive=greed_punish,
                reason=(
                    f"{source} combat rush={summary.weighted_early_pressure_rate:.2f} "
                    f"air={summary.weighted_air_tech_rate:.2f} muta={summary.weighted_muta_rate:.2f} "
                    f"greed={summary.weighted_greed_rate:.2f}"
                ),
            )

        scout_bias = ScoutBias(
            tech_path_early=summary.weighted_muta_rate >= 0.35 or summary.weighted_air_tech_rate >= 0.35,
            greed_watch=summary.weighted_greed_rate >= 0.45,
            pressure_watch=summary.weighted_pressure_proxy_cloak_rate >= 0.45,
            scan_bank_early=summary.weighted_muta_rate >= 0.35 or summary.weighted_air_tech_rate >= 0.35,
            reason=(
                f"{source} rates rush={summary.weighted_early_pressure_rate:.2f} "
                f"greed={summary.weighted_greed_rate:.2f} air={summary.weighted_air_tech_rate:.2f} "
                f"muta={summary.weighted_muta_rate:.2f}"
            ),
        )

        return MemoryBias(
            source=source,
            confidence=confidence,
            opening_override=opening_override,
            opening_reason=opening_reason,
            scout_bias=scout_bias,
            production_bias=production_bias,
            combat_bias=combat_bias,
        )


class TerranMemoryManager(ManagerBase):
    def __init__(self, root: Path = MEMORY_ROOT, policy: Optional[StrategyAdvisor] = None):
        super().__init__()
        self.root = Path(root)
        self.policy = policy or HeuristicMemoryPolicy()
        self.zone_manager: Optional[ZoneManager] = None
        self.intel_manager = None
        self.opponent_snapshot = OpponentMemorySnapshot(enemy_id="unknown")
        self.matchup_snapshot = MatchupMemorySnapshot(enemy_race="unknown")
        self.current_game = CurrentGameObservation()
        self.bias = MemoryBias()
        self.enemy_race_key = "unknown"
        self.opponent_id = "unknown"
        self.write_completed = False

    async def start(self, knowledge: "Knowledge"):
        await super().start(knowledge)
        self.zone_manager = knowledge.get_required_manager(ZoneManager)
        from terranbot.intel import AdaptiveTerranIntelManager

        self.intel_manager = knowledge.get_manager(AdaptiveTerranIntelManager)
        self.enemy_race_key = race_key(self.ai.enemy_race)
        self.opponent_id = str(self.ai.opponent_id or "anonymous")
        self.opponent_snapshot = load_opponent_snapshot(self.root, self.opponent_id)
        self.matchup_snapshot = load_matchup_snapshot(self.root, self.enemy_race_key)
        self.bias = self.policy.compute_bias(self.ai.enemy_race, self.opponent_snapshot, self.matchup_snapshot)
        self.write_completed = False

    async def update(self):
        self._observe_current_game()

    async def post_update(self):
        pass

    async def on_end(self, game_result: Result):
        if self.write_completed:
            return
        self._observe_current_game()
        record = self._build_record(game_result)
        self.opponent_snapshot.games.append(record)
        self.matchup_snapshot.games.append(record)
        write_opponent_snapshot(self.root, self.opponent_snapshot)
        write_matchup_snapshot(self.root, self.matchup_snapshot)
        self.write_completed = True

    def _build_record(self, game_result: Result) -> MemoryGameRecord:
        profile = self._current_profile() or EnemyTechProfile(enemy_race=self.ai.enemy_race)
        opener_used = ""
        final_active_build = ""
        if self.intel_manager is not None:
            if self.intel_manager.opening_build is not None:
                opener_used = self.intel_manager.opening_build.value
            if self.intel_manager.active_build is not None:
                final_active_build = self.intel_manager.active_build.value

        return MemoryGameRecord(
            timestamp=datetime.now(timezone.utc).isoformat(),
            enemy_race=self.enemy_race_key,
            result=result_to_int(game_result),
            opener_used=opener_used,
            final_active_build=final_active_build,
            enemy_plan_family=self._enemy_plan_family(profile),
            early_pressure=self.current_game.early_pressure,
            proxy=self.current_game.proxy,
            greed=self.current_game.greed,
            air_tech=self.current_game.air_tech,
            muta=self.current_game.muta,
            hidden_base=self.current_game.hidden_base,
            cloak=self.current_game.cloak,
            first_attack_time=self.current_game.first_attack_time,
            duration=self.ai.time,
        )

    def _current_profile(self) -> Optional[EnemyTechProfile]:
        if self.intel_manager is None:
            return None
        return getattr(self.intel_manager, "enemy_profile", None)

    def _observe_current_game(self):
        profile = self._current_profile()
        if profile is not None:
            self.current_game.early_pressure |= (
                profile.worker_rush
                or profile.one_base_all_in
                or profile.early_pressure
                or profile.ground_flood
                or profile.tvz_plan in {TvZPlan.POOL_FIRST_PRESSURE, TvZPlan.LING_FLOOD, TvZPlan.ROACH_BUST}
            )
            self.current_game.proxy |= profile.proxy
            self.current_game.greed |= (
                profile.fast_expand
                or profile.greedy_third
                or profile.tvz_plan == TvZPlan.GREEDY_HATCH
                or (profile.enemy_expansions >= 3 and self.ai.time <= 6 * 60)
            )
            self.current_game.air_tech |= (
                profile.fast_air
                or profile.pre_spire_suspected
                or profile.cloak_tech
                or profile.tvz_plan in {TvZPlan.LAIR_TECH, TvZPlan.PRE_SPIRE_SUSPECTED, TvZPlan.SPIRE_MUTA}
            )
            self.current_game.cloak |= profile.cloak_tech
            # Only persist explicit muta/spire evidence. The broader ling_bane_muta
            # battlefield shape is useful live, but it is too noisy for long-term memory.
            self.current_game.muta |= profile.tvz_plan == TvZPlan.SPIRE_MUTA

        if self.cache.enemy({UnitTypeId.MUTALISK}).exists:
            self.current_game.muta = True
            self.current_game.air_tech = True

        if self.zone_manager is not None:
            self.current_game.hidden_base |= any(zone.is_enemys for zone in self.zone_manager.enemy_expansion_zones[3:])
            if self.current_game.first_attack_time is None:
                for zone in self.zone_manager.our_zones:
                    if zone.is_ours and (zone.is_under_attack or zone.known_enemy_power.power > 10):
                        self.current_game.first_attack_time = self.ai.time
                        break

    def _enemy_plan_family(self, profile: EnemyTechProfile) -> str:
        if profile.enemy_race == Race.Zerg and profile.tvz_plan != TvZPlan.UNKNOWN:
            return profile.tvz_plan.value
        if self.current_game.proxy:
            return "proxy"
        if self.current_game.cloak:
            return "cloak"
        if self.current_game.muta:
            return "muta"
        if self.current_game.air_tech:
            return "air_tech"
        if self.current_game.early_pressure:
            return "early_pressure"
        if self.current_game.greed:
            return "greed"
        return "unknown"
