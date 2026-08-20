"""エージェント実装差分(2ディレクトリ)のN>=300 A/Bテスト(2026-07-25)。

ab_test_beam_scale.py(env差分A/B)の姉妹版: 同一対戦相手に対して
baseline側agent dirとvariant側agent dirを同条件(USE_SEARCH=1)で回しz検定する。
stage60の最小ルール仮説(Gymサーチ後回し)のようなmain.pyコード差分の勝率ゲート用。

1マッチアップ=1サブプロセス隔離、tag別workerファイルで並列安全(既存A/B群と同一設計)。

使い方:
    PYTHONUTF8=1 C:/venvs/ptcg/Scripts/python.exe tools/ab_test_agent_variant.py \
        <baseline_agent_dir> <variant_agent_dir> <opponent_key> <n> [tag]
    例: ... ab_test_agent_variant.py data/roster_agents/_tmp_gym_demote_baseline \
        data/roster_agents/_tmp_gym_demote_variant crustle_megakangaskhan_proxy 300 gymdemote_crustle
"""
import json
import math
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_WORKER = r'''
import sys, os, importlib.util

my_dir = sys.argv[1]
opp_dir = sys.argv[2]
n = int(sys.argv[3])

cg_parent = my_dir if os.path.isdir(os.path.join(my_dir, "cg")) else opp_dir
sys.path.insert(0, cg_parent)

from cg import game as cg_game
from cg.api import to_observation_class


def load_module(name, main_dir):
    spec = importlib.util.spec_from_file_location(name, os.path.join(main_dir, "main.py"))
    mod = importlib.util.module_from_spec(spec)
    cwd = os.getcwd()
    os.chdir(main_dir)
    try:
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
    return mod


my_mod = load_module("my_mod", my_dir)
opp_mod = load_module("opp_mod", opp_dir)

with open(os.path.join(my_dir, "deck.csv"), encoding="ascii") as f:
    my_deck = [int(x.strip()) for x in f if x.strip()]
with open(os.path.join(opp_dir, "deck.csv"), encoding="utf-8") as f:
    opp_deck = [int(x.strip().split(",")[0]) for x in f if x.strip() and not x.startswith("#")]

wins = 0
losses = 0
errs = 0

for g in range(n):
    try:
        obs, _ = cg_game.battle_start(my_deck, opp_deck)
        if obs is None:
            errs += 1
            continue
        for _ in range(4000):
            oc = to_observation_class(obs)
            res = oc.current.result if oc.current is not None else -1
            if res is not None and res >= 0:
                cg_game.battle_finish()
                if res == 0:
                    wins += 1
                elif res == 1:
                    losses += 1
                break
            ag = my_mod.agent if oc.current.yourIndex == 0 else opp_mod.agent
            obs = cg_game.battle_select(ag(obs))
        else:
            cg_game.battle_finish()
            errs += 1
    except Exception:
        errs += 1
        try:
            cg_game.battle_finish()
        except Exception:
            pass

print(f"RESULT wins={wins} losses={losses} errs={errs} n={n}")
'''


def run_side(agent_dir, opp_key, n, tag, side):
    opp_dir = os.path.join(ROOT, "data", "roster_agents", opp_key)
    worker_path = os.path.join(ROOT, "tools", f"_ab_agent_variant_worker_{tag}_{side}.py")
    with open(worker_path, "w", encoding="utf-8") as f:
        f.write(_WORKER)
    env = dict(os.environ)
    # 既定は本番同条件(探索ON)だが、シェルからの上書きを通す(SSOT §4 #23-2の罠:
    # ハードコードすると USE_SEARCH=0 が worker に届かず「探索OFFでも症状が残る」という
    # 誤った切り分け結論を生む。46回目セッションで実際に踏んだ)。
    env["USE_SEARCH"] = os.environ.get("USE_SEARCH", "1")
    env["PYTHONUTF8"] = "1"
    # BEAM_MAXD も同様に通す(探索深度の切り分け用)
    if "BEAM_MAXD" in os.environ:
        env["BEAM_MAXD"] = os.environ["BEAM_MAXD"]
    proc = subprocess.run(
        [sys.executable, worker_path, agent_dir, opp_dir, str(n)],
        capture_output=True, text=True, cwd=ROOT, env=env,
    )
    out = proc.stdout.strip().splitlines()
    result_line = next((l for l in out if l.startswith("RESULT")), None)
    if result_line is None:
        raise RuntimeError(f"worker failed: stdout={proc.stdout!r} stderr={proc.stderr[-2000:]!r}")
    parts = dict(kv.split("=") for kv in result_line.replace("RESULT ", "").split())
    return {k: int(v) for k, v in parts.items()}


def z_score(w1, n1, w2, n2):
    p = (w1 + w2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return 0.0
    return (w2 / n2 - w1 / n1) / se


def main():
    baseline_dir = os.path.join(ROOT, sys.argv[1]) if not os.path.isabs(sys.argv[1]) else sys.argv[1]
    variant_dir = os.path.join(ROOT, sys.argv[2]) if not os.path.isabs(sys.argv[2]) else sys.argv[2]
    opp_key = sys.argv[3]
    n = int(sys.argv[4]) if len(sys.argv) > 4 else 300
    tag = sys.argv[5] if len(sys.argv) > 5 else f"variant_{opp_key}"

    print(f"running baseline({sys.argv[1]}) vs {opp_key} n={n}...", flush=True)
    base_result = run_side(baseline_dir, opp_key, n, tag, "base")
    print(f"baseline: {base_result}", flush=True)

    print(f"running variant({sys.argv[2]}) vs {opp_key} n={n}...", flush=True)
    var_result = run_side(variant_dir, opp_key, n, tag, "var")
    print(f"variant: {var_result}", flush=True)

    w1, n1 = base_result["wins"], base_result["n"]
    w2, n2 = var_result["wins"], var_result["n"]
    z = z_score(w1, n1, w2, n2)
    print(f"z={z:.3f} baseline_wr={100*w1/n1:.1f}% variant_wr={100*w2/n2:.1f}%")

    out_path = os.path.join(ROOT, "tools", f"_ab_agent_variant_result_{tag}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({
            "opponent": opp_key, "n": n,
            "baseline_dir": sys.argv[1], "variant_dir": sys.argv[2],
            "baseline": base_result, "variant": var_result,
            "z": z,
        }, f, indent=2)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
