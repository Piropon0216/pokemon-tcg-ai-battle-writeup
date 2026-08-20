"""★B3ガードの発火率プローブ(86回目、勝ち筋ループC)。

★なぜ勝率A/Bだけでは足りないか(CLAUDE.md「新規ロジック実装時の発火確認」):
  勝率が動かなかったとき、原因は2つあって**区別がつかない**:
    (a) 分岐は発火しているが、勝敗に影響しなかった
    (b) ★そもそも一度も発火していない(= ロジックは何も変わっていない)
  過去に同型の「コード上は実装されているが一度も発火しない」バグが複数回起きている。
  → ★**分母(提示)と分子(採用)を数える**。KPT ループ B と同じ作法。

計測するもの:
  offered : Boss's Orders が legal な選択肢として提示された回数
  held    : ★B3ガードが発火して 400 を返した回数(= 温存した回数)
  played  : 14500 帯(従来のフォールバック)で Boss を撃った回数
  chosen_boss : 実際に Boss が最終的に選ばれた回数

使い方:
  PYTHONUTF8=1 C:/venvs/ptcg/Scripts/python.exe tools/probe_b3_hold_boss.py \
      _tmp_b3_variant crustle_megakangaskhan_proxy 40
"""
import collections
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(agent_dir, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(agent_dir, "main.py"))
    mod = importlib.util.module_from_spec(spec)
    cwd = os.getcwd()
    os.chdir(agent_dir)
    try:
        spec.loader.exec_module(mod)
    finally:
        os.chdir(cwd)
    return mod


def main():
    agent = sys.argv[1] if len(sys.argv) > 1 else "_tmp_b3_variant"
    opp_key = sys.argv[2] if len(sys.argv) > 2 else "crustle_megakangaskhan_proxy"
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 40

    my_dir = os.path.join(ROOT, "data", "roster_agents", agent)
    opp_dir = os.path.join(ROOT, "data", "roster_agents", opp_key)
    cg_parent = my_dir if os.path.isdir(os.path.join(my_dir, "cg")) else opp_dir
    sys.path.insert(0, cg_parent)

    from cg import game as cg_game
    from cg.api import to_observation_class

    my_mod = load(my_dir, "my_mod")
    opp_mod = load(opp_dir, "opp_mod")

    with open(os.path.join(my_dir, "deck.csv"), encoding="ascii") as f:
        my_deck = [int(x.strip()) for x in f if x.strip()]
    with open(os.path.join(opp_dir, "deck.csv"), encoding="utf-8") as f:
        opp_deck = [int(x.strip().split(",")[0]) for x in f if x.strip() and not x.startswith("#")]

    # ---- score_option をラップして reason を収穫する(本体は変更しない) -------
    counts = collections.Counter()
    orig = my_mod.score_option

    def traced(obs, opt):
        s, why = orig(obs, opt)
        if isinstance(why, str) and "Boss's Orders" in why:
            if why.startswith("hold Boss's Orders"):
                counts["held"] += 1
            elif why == "play Boss's Orders":
                counts["played_fallback"] += 1
            else:
                counts["played_other_branch"] += 1
        return s, why

    my_mod.score_option = traced

    wins = losses = errs = 0
    for _g in range(n):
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

    print(f"agent={agent} opp={opp_key} n={n} W={wins} L={losses} errs={errs}")
    print(f"  held (B3 guard fired)      = {counts['held']}")
    print(f"  played_fallback (14500)    = {counts['played_fallback']}")
    print(f"  played_other_branch        = {counts['played_other_branch']}")
    tot = counts["held"] + counts["played_fallback"]
    if tot:
        print(f"  ★fallback 局面のうち温存した割合 = {counts['held'] / tot * 100:.1f}%")
    else:
        print("  ★fallback 局面が一度も来ていない(= この修正は実戦で無効)")


if __name__ == "__main__":
    sys.exit(main())
