import sub_module

from pathlib import Path
from types import SimpleNamespace

from sc2.data import Race

from terranbot.memory import (
    CombatBias,
    CurrentGameObservation,
    HeuristicMemoryPolicy,
    MatchupMemorySnapshot,
    MemoryGameRecord,
    OpponentMemorySnapshot,
    ProductionBias,
    ScoutBias,
    TerranMemoryManager,
    load_matchup_snapshot,
    load_opponent_snapshot,
    summarize_records,
    write_matchup_snapshot,
    write_opponent_snapshot,
)
from terranbot.strategy import EnemyTechProfile, TerranBuildId, TvZPlan


def make_record(
    *,
    timestamp: str,
    enemy_race: str = "zerg",
    result: int = 1,
    opener_used: str = TerranBuildId.HELLION_BANSHEE.value,
    final_active_build: str = TerranBuildId.BIO.value,
    enemy_plan_family: str = "unknown",
    early_pressure: bool = False,
    proxy: bool = False,
    greed: bool = False,
    air_tech: bool = False,
    muta: bool = False,
    hidden_base: bool = False,
    cloak: bool = False,
):
    return MemoryGameRecord(
        timestamp=timestamp,
        enemy_race=enemy_race,
        result=result,
        opener_used=opener_used,
        final_active_build=final_active_build,
        enemy_plan_family=enemy_plan_family,
        early_pressure=early_pressure,
        proxy=proxy,
        greed=greed,
        air_tech=air_tech,
        muta=muta,
        hidden_base=hidden_base,
        cloak=cloak,
        first_attack_time=120.0 if early_pressure else None,
        duration=600.0,
    )


def test_memory_file_round_trip_and_summary_recompute(tmp_path: Path):
    opponent = OpponentMemorySnapshot(
        enemy_id="example-opponent",
        games=[
            make_record(timestamp="2026-04-01T00:00:00Z", enemy_race="zerg", greed=True),
            make_record(timestamp="2026-04-02T00:00:00Z", enemy_race="zerg", early_pressure=True),
        ],
    )
    write_opponent_snapshot(tmp_path, opponent)

    loaded = load_opponent_snapshot(tmp_path, "example-opponent")
    assert len(loaded.games) == 2
    assert loaded.summary_for("zerg").relevant_games == 2
    assert loaded.summary_for("zerg").weighted_early_pressure_rate > 0.0
    assert loaded.summary_for("zerg").weighted_greed_rate > 0.0


def test_matchup_file_round_trip_and_summary_recompute(tmp_path: Path):
    matchup = MatchupMemorySnapshot(
        enemy_race="protoss",
        games=[
            make_record(timestamp="2026-04-01T00:00:00Z", enemy_race="protoss", proxy=True),
            make_record(timestamp="2026-04-02T00:00:00Z", enemy_race="protoss", cloak=True),
        ],
    )
    write_matchup_snapshot(tmp_path, matchup)

    loaded = load_matchup_snapshot(tmp_path, "protoss")
    assert loaded.summary.relevant_games == 2
    assert loaded.summary.weighted_proxy_rate > 0.0
    assert loaded.summary.weighted_cloak_rate > 0.0


def test_summarize_records_recency_weights_newer_games_more_heavily():
    summary = summarize_records(
        [
            make_record(timestamp="2026-04-01T00:00:00Z", enemy_race="zerg", early_pressure=False),
            make_record(timestamp="2026-04-02T00:00:00Z", enemy_race="zerg", early_pressure=True),
        ],
        "zerg",
    )
    assert 0.55 < summary.weighted_early_pressure_rate < 0.65


def test_heuristic_policy_returns_neutral_bias_below_thresholds():
    policy = HeuristicMemoryPolicy()
    opponent = OpponentMemorySnapshot(
        enemy_id="rush-zerg",
        games=[
            make_record(timestamp="2026-04-01T00:00:00Z", enemy_race="zerg", early_pressure=True),
            make_record(timestamp="2026-04-02T00:00:00Z", enemy_race="zerg", early_pressure=True),
        ],
    )
    opponent.recompute_summaries()
    matchup = MatchupMemorySnapshot(enemy_race="zerg")
    matchup.recompute_summary()

    bias = policy.compute_bias(Race.Zerg, opponent, matchup)
    assert bias.source == "none"
    assert bias.opening_override is None
    assert bias.scout_bias == ScoutBias()
    assert bias.production_bias == ProductionBias()
    assert bias.combat_bias == CombatBias()


def test_heuristic_policy_flips_tvz_opener_after_repeated_rush_history():
    policy = HeuristicMemoryPolicy()
    opponent = OpponentMemorySnapshot(
        enemy_id="rush-zerg",
        games=[
            make_record(timestamp="2026-04-01T00:00:00Z", enemy_race="zerg", early_pressure=True),
            make_record(timestamp="2026-04-02T00:00:00Z", enemy_race="zerg", early_pressure=True),
            make_record(timestamp="2026-04-03T00:00:00Z", enemy_race="zerg", early_pressure=True),
        ],
    )
    opponent.recompute_summaries()
    matchup = MatchupMemorySnapshot(enemy_race="zerg")
    matchup.recompute_summary()

    bias = policy.compute_bias(Race.Zerg, opponent, matchup)
    assert bias.source == "opponent"
    assert bias.opening_override == TerranBuildId.TWO_ONE_ONE
    assert bias.scout_bias.pressure_watch is True
    assert bias.production_bias.safe_ground is True
    assert bias.combat_bias.delay_move_out is True


def test_heuristic_policy_uses_matchup_fallback_for_repeated_muta_history():
    policy = HeuristicMemoryPolicy()
    opponent = OpponentMemorySnapshot(enemy_id="mixed-zerg")
    opponent.recompute_summaries()
    matchup = MatchupMemorySnapshot(
        enemy_race="zerg",
        games=[
            make_record(timestamp="2026-04-01T00:00:00Z", enemy_race="zerg", air_tech=True, muta=True),
            make_record(timestamp="2026-04-02T00:00:00Z", enemy_race="zerg", air_tech=True, muta=True),
            make_record(timestamp="2026-04-03T00:00:00Z", enemy_race="zerg", air_tech=True, muta=True),
            make_record(timestamp="2026-04-04T00:00:00Z", enemy_race="zerg", air_tech=True, muta=True),
            make_record(timestamp="2026-04-05T00:00:00Z", enemy_race="zerg", air_tech=True, muta=True),
            make_record(timestamp="2026-04-06T00:00:00Z", enemy_race="zerg", air_tech=True, muta=True),
        ],
    )
    matchup.recompute_summary()

    bias = policy.compute_bias(Race.Zerg, opponent, matchup)
    assert bias.source == "matchup"
    assert bias.opening_override is None
    assert bias.scout_bias.tech_path_early is True
    assert bias.scout_bias.scan_bank_early is True
    assert bias.production_bias.safe_anti_air is True
    assert bias.combat_bias.delay_move_out is True


def test_heuristic_policy_marks_greed_history_for_counterpush_and_drop_bias():
    policy = HeuristicMemoryPolicy()
    opponent = OpponentMemorySnapshot(
        enemy_id="greedy-zerg",
        games=[
            make_record(timestamp="2026-04-01T00:00:00Z", enemy_race="zerg", greed=True),
            make_record(timestamp="2026-04-02T00:00:00Z", enemy_race="zerg", greed=True),
            make_record(timestamp="2026-04-03T00:00:00Z", enemy_race="zerg", greed=True),
        ],
    )
    opponent.recompute_summaries()
    matchup = MatchupMemorySnapshot(enemy_race="zerg")
    matchup.recompute_summary()

    bias = policy.compute_bias(Race.Zerg, opponent, matchup)
    assert bias.source == "opponent"
    assert bias.production_bias.greed_punish is True
    assert bias.combat_bias.prefer_counterpush is True
    assert bias.combat_bias.drop_aggressive is True


def test_heuristic_policy_flips_tvp_safe_bio_on_proxy_cloak_history():
    policy = HeuristicMemoryPolicy()
    opponent = OpponentMemorySnapshot(
        enemy_id="pressure-protoss",
        games=[
            make_record(timestamp="2026-04-01T00:00:00Z", enemy_race="protoss", proxy=True),
            make_record(timestamp="2026-04-02T00:00:00Z", enemy_race="protoss", cloak=True),
            make_record(timestamp="2026-04-03T00:00:00Z", enemy_race="protoss", early_pressure=True),
        ],
    )
    opponent.recompute_summaries()
    matchup = MatchupMemorySnapshot(enemy_race="protoss")
    matchup.recompute_summary()

    bias = policy.compute_bias(Race.Protoss, opponent, matchup)
    assert bias.source == "opponent"
    assert bias.opening_override == TerranBuildId.BIO


def test_memory_manager_does_not_persist_muta_from_ling_bane_muta_shape():
    manager = TerranMemoryManager()
    manager.current_game = CurrentGameObservation()
    manager.ai = SimpleNamespace(time=330.0)
    manager.zone_manager = None
    manager.cache = SimpleNamespace(enemy=lambda unit_types: SimpleNamespace(exists=False))
    manager.intel_manager = SimpleNamespace(
        enemy_profile=EnemyTechProfile(
            enemy_race=Race.Zerg,
            ling_bane_muta=True,
            tvz_plan=TvZPlan.LING_FLOOD,
        )
    )

    manager._observe_current_game()

    assert manager.current_game.early_pressure is True
    assert manager.current_game.air_tech is False
    assert manager.current_game.muta is False


def test_memory_manager_persists_muta_from_explicit_spire_evidence():
    manager = TerranMemoryManager()
    manager.current_game = CurrentGameObservation()
    manager.ai = SimpleNamespace(time=390.0)
    manager.zone_manager = None
    manager.cache = SimpleNamespace(enemy=lambda unit_types: SimpleNamespace(exists=False))
    manager.intel_manager = SimpleNamespace(
        enemy_profile=EnemyTechProfile(
            enemy_race=Race.Zerg,
            tvz_plan=TvZPlan.SPIRE_MUTA,
        )
    )

    manager._observe_current_game()

    assert manager.current_game.air_tech is True
    assert manager.current_game.muta is True
