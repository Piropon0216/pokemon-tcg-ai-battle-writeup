# -*- coding: utf-8 -*-
"""★★意思決定の要件テーブル + 網羅テスト(81回目、ユーザー指摘で全面再設計)。

ユーザー指摘(2件):
  1.「**要件ベースできちんとリスト化できてる?** 96件あるなら、それぞれの
     **テスト要件をテーブル化**して。**無駄な重複などで件数を稼ぐのは認めません**。
     **どういうシチュエーションで何を試すのか、そしてその結果はどうだったのか**を
     必ずレポートに出してください」
  2.「とくに、**進化スピード**と、**立ち回り**関係についてユースケースや、
     **実際の敗北要因**からできるだけ重複しないように網羅してね」

★旧版(evolution_decision_tree_test.py)の不備: 直積で96ケース作ったが、判定に効く変数で
  正規化すると**本質的に異なるのは30件、69%が等価な重複**だった = 件数を稼いでいただけ。
  本ファイルは **1要件 = 1テスト**で、重複は check_uniqueness() が機械的に検出する。

★要件の出どころ(すべて実在の根拠に紐づける。思いつきで件数を増やさない):
  - **E系(進化スピード)**: GX 到達が律速。route の穴は81回目に実戦バグとして表面化
  - **P系(立ち回り/場の維持)**: ベンチ0で負ける・エンジンを枯らす等
  - **L系(実際の敗北要因)**: ユーザーが実戦スクショで発見した敗着、および
    敗因センサス(tools/loss_cause_census.py)の大分類
  - **M系(対面固有)**: META_COUNTERPLAY.md の一般則 G1〜G9 に対応

使い方:
    PYTHONUTF8=1 C:/venvs/ptcg/Scripts/python.exe tools/decision_requirements.py <agent>
    PYTHONUTF8=1 C:/venvs/ptcg/Scripts/python.exe tools/decision_requirements.py <agent> --md
"""
from __future__ import annotations
import argparse, importlib.util, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_agent(agent):
    ad = os.path.join(ROOT, "data", "roster_agents", agent)
    sys.path.insert(0, ad)
    spec = importlib.util.spec_from_file_location("m_" + agent, os.path.join(ad, "main.py"))
    m = importlib.util.module_from_spec(spec)
    cwd = os.getcwd(); os.chdir(ad)
    try:
        spec.loader.exec_module(m)
    finally:
        os.chdir(cwd)
    return m


# ---------------------------------------------------------------- 盤面ビルダ
class _Card:
    def __init__(self, c): self.id = c


def _attack_ids_of(M, card_id):
    """cardId -> その個体が持つ attackId の並び(cg.api の実データ)。

    ★kind="retreat" で「退避 vs 攻撃」を同じ土俵に並べるために使う。
      attackId を推測で埋めると score_option の打点判定が壊れるので実データから引く。
    """
    try:
        import cg.api as _api
        for c in _api.all_card_data():
            if c.cardId == card_id:
                return tuple(c.attacks or ())
    except Exception:
        pass
    return ()


def _mk_env(M):
    HP = {M.IMPIDIMP: 70, M.MORGREM: 100, M.GRIMMSNARL_EX: 320,
          M.MUNKIDORI: 110, M.FROSLASS: 90, M.SNORUNT: 70}

    class Mon:
        def __init__(self, cid, e=0, dmg=0):
            self.id = cid
            self.energies = [7] * e
            self.maxHp = HP.get(cid, 100)
            self.hp = max(1, self.maxHp - dmg)
            self.serial = id(self)
            self.tools = []

    class PS:
        def __init__(self, hand=(), act=None, bench=()):
            self.hand = [_Card(c) for c in hand]
            self.active = [act] if act is not None else []
            self.bench = list(bench)
            self.benchMax = 5
            self.prize = [_Card(0)] * 6
            self.discard = []
            self.deckCount = 40

    class Cur:
        def __init__(self, me, op, stadium):
            self.yourIndex = 0
            self.players = [me, op]
            self.stadium = [_Card(c) for c in stadium]
            self.supporterPlayed = False
            self.turn = 5

    class Obs:
        def __init__(self, me, op, stadium=()):
            self.current = Cur(me, op, stadium)
            self.select = None

    class Sel:
        pass

    class Opt:
        def __init__(self, t, i, area):
            self.type = t; self.index = i; self.area = area
            self.playerIndex = None; self.inPlayArea = None; self.inPlayIndex = None

    return Mon, PS, Obs, Sel, Opt


# ---------------------------------------------------------------- 要件テーブル
def build_requirements(M):
    """1行 = 1つの独立した意思決定要件。`kind` が検証方法を決める。

    kind="search": 山札候補から1枚選ぶ(Gym/Petrel/Poké Pad の TO_HAND)
    kind="play"  : 手札からプレイするカードを選ぶ(MAIN の PLAY)
    """
    I, Mo, G = M.IMPIDIMP, M.MORGREM, M.GRIMMSNARL_EX
    MU, FR, SN = M.MUNKIDORI, M.FROSLASS, M.SNORUNT
    RC, PAD, GYM = M.RARE_CANDY, M.POKE_PAD, M.SPIKEMUTH_GYM
    POF, PET, DE = M.BUDDY_BUDDY_POFFIN, M.PETREL, 7
    ALL3 = (I, Mo, G)
    R = []

    # ============ E系: 進化スピード(GX到達が律速) ============
    R.append(dict(id="E1", kind="search", cat="進化スピード",
        field=(), hand=(), pool=ALL3, expect=I,
        situation="場にマリィ系が0体",
        rationale="Stage1/2 は場に進化元がないと出せない。種が全ての起点"))
    R.append(dict(id="E2", kind="search", cat="進化スピード",
        field=(I,), hand=(), pool=ALL3, expect=Mo,
        situation="場に Impidimp のみ / 手札に GX もアメも無い",
        rationale="★実戦バグ(Hunor Laczkó 戦)。Morgrem を乗せれば次ターン GX 圏。"
                  "旧実装は経路未定義で全候補同点→Impidimp を再取得していた"))
    R.append(dict(id="E3", kind="search", cat="進化スピード",
        field=(I,), hand=(RC,), pool=ALL3, expect=G,
        situation="場に Impidimp / 手札に Rare Candy / 山に GX",
        rationale="アメで 646→648 の1段飛ばし。GX が最短ピース"))
    R.append(dict(id="E4", kind="search", cat="進化スピード",
        field=(Mo,), hand=(), pool=ALL3, expect=G,
        situation="場に Morgrem / GX は場にも手札にも無い",
        rationale="GX を取れば次ターン進化して Punk Up が起動する"))
    R.append(dict(id="E5", kind="search", cat="進化スピード",
        field=(I,), hand=(), pool=(I, Mo), expect=Mo,
        situation="★GX がサイド落ち/枯渇(山に無い) / 場に Impidimp",
        rationale="山に無いカードを前提にした判定になっていないかの検証。"
                  "GX が引けなくても Morgrem まで進めるのが最善"))
    R.append(dict(id="E6", kind="play", cat="進化スピード",
        field=(Mo,), hand=(G, RC, DE), pool=(), expect=G,
        situation="場に Morgrem / 手札に GX とアメ",
        rationale="今ターン進化して Punk Up(最大5枚)を起動できる。"
                  "アメは不要(Morgrem からは直接乗る)"))

    # ============ P系: 立ち回り(場の維持・エンジン) ============
    R.append(dict(id="P1", kind="play", cat="立ち回り",
        field=(I,), hand=(I, PET, DE), pool=(), expect=I, opp_threat=True,
        situation="★ベンチ0体 / 手札に種 / ★相手が武装していて次の一撃で落とされる",
        rationale="★実戦バグ(和田竜一戦)。ベンチ0でアクティブがKOされると即敗北。"
                  "種の設置は他の何より優先される。"
                  "★82回目に盤面を訂正: 相手をエネ0(打点0)のままにしていたため"
                  "『相手に殴られる状況』という記述と盤面が食い違っていた"
                  "(危機判定が偽になるのが正しい盤面だった)"))
    R.append(dict(id="P2", kind="search", cat="立ち回り",
        field=(I,), hand=(), pool=(POF, I, Mo), expect=POF,
        situation="★ベンチが薄い / 山に Poffin",
        rationale="★実戦指摘。Poffin は HP70以下のたねを**2体まとめてベンチに出す**。"
                  "旧実装は定数のみで参照ゼロだった(§4 #11型)"))
    # ★82回目(ユーザー指示):「P3は副作用少なければ ATTACH_TO 用の kind を足す方向で
    #   特定できるようにすべきでは。**エネルギー手張り問題は地味に大きそう**」
    # → kind="attach" を新設し、**未定義だった P3 を実測可能な要件に作り直した**。
    #   targets=(場のポケモンを指す指定) を候補として列挙し、装着先の判断を直接測る。
    R.append(dict(id="P3", kind="attach", cat="立ち回り:手張り",
        field=(G, MU), hand=(DE,), pool=(), targets=("active", ("bench", 0)),
        expect=MU,
        situation="★手張り先が GX(場に確立済み)と 0エネ Munkidori の2択",
        rationale="★定石(複数ソース一致): Punk Up は『マリィの』にしか届かないので "
                  "**Munkidori には手張りが唯一の供給路**。Adrena-Brain は悪エネが"
                  "付いていないと**発動すらしない**。旧実装は GX 確立後に "
                  "Munkidori 手張りが 32000→10000 へ落ちるゲートの向きが逆だった"))
    R.append(dict(id="P4", kind="attach", cat="立ち回り:手張り",
        field=(G, MU), hand=(DE,), pool=(), targets=("active", ("bench", 0)),
        bench_energy={0: 1}, expect=G,
        situation="★Munkidori には既に悪エネが1枚ある / 手張り先は GX と Munkidori",
        rationale="★P3 の裏返し。Adrena-Brain は1枚で発動するので、2枚目以降を "
                  "Munkidori に注ぐのは過剰投資。GX の攻撃コストへ回すべき。"
                  "『Munkidori 最優先』を無条件に適用していないかの検証"))
    R.append(dict(id="P5", kind="attach", cat="立ち回り:手張り",
        field=(I, MU, Mo), hand=(DE,), pool=(), targets=("active", ("bench", 0)),
        bench_energy={1: 2}, opp_threat=True, expect=I,
        situation="★LC-ENERGY-DEAD(83回目、直近10提出220試合の実測で最頻の敗因、"
                  "負け28.8%/勝ち6.0%)。アクティブ Impidimp がエネ0で相手GXの一撃圏内 "
                  "/ ベンチに Munkidori(0エネ)と Morgrem(2エネ、今すぐ攻撃可能)の両方 "
                  "/ 手張り先は Active と Munkidori の2択",
        rationale="★Munkidori最優先(通常時は正しい、Luca実測88%一致)の例外を1つだけ "
                  "設けるべき局面。Morgremという『撤退した先に本当に殴れる駒』が既に "
                  "エネ充足済みでベンチに控えているので、Active にエネを1枚付ければ "
                  "RETREAT分岐が既に持つ安全確認(has_ready_bench)付きの撤退経路が "
                  "初めて成立する。ベンチに攻撃可能な駒がいない場合は逆にMunkidori優先 "
                  "のままが正しい(→この要件はGX/Munkidori優先バグを再現しないよう "
                  "P3/P4とは field を分けている)"))
    R.append(dict(id="P6", kind="promote", cat="立ち回り:昇格先選択",
        field=(G, SN), hand=(), pool=(), bench_energy={0: 2},
        opp_active_id=M.ALAKAZAM_MEG_POWERFUL_HAND_ID,
        opp_active_energy=1, opp_hand_count=18, expect=SN,
        situation="★KO直後の後継アクティブ選択(SWITCH/TO_ACTIVE)。相手はAlakazam(MEG)"
                  "でPowerful Hand(手札1枚につきダメカン2個=20点)の脅威が手札18枚で"
                  "360点に達し、320HPのGrimmsnarl exを即死させる圏内。ベンチ候補は"
                  "攻撃可能なGrimmsnarl ex(エネ2)とSnorunt(壁、エネ0)の2択",
        rationale="★実リプレイ(episode 92722080、Alakazam対面のACE-EXPOSED)で確認: "
                  "main.pyのSWITCH/TO_ACTIVE分岐(2453行目)はGrimmsnarl exが攻撃可能なら"
                  "無条件に30000点を与えており、相手の脅威度(opp_max_attack_damage)を"
                  "一切見ていなかった(main.py:456-458のコメントで『SWITCH/TO_ACTIVE側は"
                  "見送り』と自己申告されていた既知の欠落)。RETREAT分岐には既にある"
                  "lethal_next相当の判定をここにも適用すべき局面。即死が確定するなら"
                  "壁(Snorunt)を前に出す方が正しい(Grimmsnarl exは温存)"))
    # ★P7 は 85回目に**撤回**した(欠番。IDは再利用しない)。
    #
    # 初版の P7 は「相手が確殺打点を持つとき、エースではなく Munkidori を前に出す」
    # を期待値にしていたが、**期待値そのものが誤り**だった。
    #
    # ★ユーザー指摘(訂正の起点):
    #   「退避しても代わりに何か出さないといけない。Munkidori を出しても相手を倒せないので
    #     退避先にはならない。退避先は『相手を倒せる＋相手に倒されない』に限定すべきでは。
    #     そうじゃないと単に先延ばしにして1サイド献上しただけの無駄撤退。エネも2つ減る」
    #
    # ★カード実測(cg.api)で裏取り:
    #   Munkidori Mind Bend   cost=[5,0] = 超1+無色1
    #   Froslass  Frost Smash cost=[3,0] = 水1+無色1
    #   Snorunt   Chilly      cost=[3]   = 水1
    #   → 本デッキのエネは**悪(7)10枚のみ**。この3種は**構造的に一生攻撃できない**。
    #     Munkidori を前に出しても殴り返せず、**1サイド献上+エネ2枚損**にしかならない。
    #
    # ★併せて判明: `can_attack_this_turn` は `len(energies) >= min_attack_cost` と
    #   **枚数しか見ない**ため、悪エネ2枚の Munkidori に True を返す(実際は撃てない)。
    #   初版はこの戻り値を信じて「エネ付き退避先が79件あった」と数えていた。
    #   ★`has_ready_bench` の許可リスト(MORGREM/GRIMMSNARL_EX)は**意図的な設計**であり
    #     バグではない(main.py の docstring が「Marnie'sライン以外は本デッキでは
    #     構造的に攻撃技を持たない」と明言している)。
    #
    # ★実測の訂正: エース決着KO 142件を「退避したと仮定して」分解すると、
    #   退避先ゼロ 78(55.3%) / 退却コスト不足 27(19.1%) / 無駄撤退 12(8.5%) /
    #   Aのみ 7 / Bのみ 6 / ★**A+B両立(価値ある撤退) 11件(7.8%)**。
    #   → registry LC-ACE-RETREAT-BLOCKED は count=80 → **11** へ下方修正済み。
    #
    # ★次にやること: A+B 成立の11件(退避先は全件 Grimmsnarl ex = 許可リスト内なので
    #   has_ready_bench は True のはず)を個別精査し、「条件を満たすのに退避しない」
    #   真の原因を特定してから要件を書き直す。**機序が未特定のまま要件を書かない**。

    # ============ RT系: 退避判断(★85回目新設。ユーザー提案) ============
    # ★ユーザー提案:「サンドボックスで盤面を再現してやってみてもいいかも。
    #   必要ならサイキ(回帰)テストの項目にしてもいいかもですね」
    #
    # ★経緯: LC-ACE-RETREAT-BLOCKED を「エースが退避せず討ち取られる敗因」として
    #   count=80 で起票したが、2段階の訂正を経て **count=0(棄却)** になった。
    #   RT系はその調査で確認できた「**正常動作**」を固定するテスト。
    #   ★バグを直すテストではなく、**正しい挙動が将来壊れるのを検出する**テスト。
    #   スコア帯を触る施策(§4 #15 で下流に波及する)を入れたときに効く。
    #
    # ★ユーザー指摘が確定させた設計原則(これがRT系の判定基準):
    #   「退避先は『相手を倒せる＋相手に倒されない』に限定すべき。
    #     そうじゃないと単に先延ばしにして1サイド献上しただけの無駄撤退。エネも2つ減る」
    #
    # ★実測(cg.api): 本デッキのエネは悪(7)のみ。Munkidori(Mind Bend cost=[5,0] 超1+無色1)/
    #   Froslass(Frost Smash [3,0] 水1+無色1)/ Snorunt(Chilly [3] 水1)は**構造的に撃てない**
    #   ので退避先になり得ない。has_ready_bench の許可リストはこれを反映した正しい設計。
    R.append(dict(id="RT1", kind="retreat", cat="退避判断:確殺優先",
        field=(G,), hand=(), pool=(), active_energy=2, active_hp=130,
        bench_extra=((G, 4, 320),), opp_active_id=M.GRIMMSNARL_EX,
        opp_active_energy=2, opp_active_hp=90,
        expect_reason_contains="KO-capable attack", expect_beats="retreat",
        situation="★ミラー。自GX 130/320(相手の Shadow Bullet 180 で確実に落ちる)/ "
                  "ベンチに満タンGX(320, エネ4)/ ★相手GXの残HP90 = **こちらの180で確殺できる**",
        rationale="★実戦3件(EP 92017952 / 89487823 / 89179311)を盤面再現したもの。"
                  "当初『退避すべきなのに退避していない敗因』と誤認したが、実装は**正しく攻撃を選ぶ**。"
                  "確殺できるなら攻撃(20180)が退避(16000)を上回るべき: "
                  "攻撃すれば**サイド2枚を取って2対2の交換**になるのに対し、"
                  "退避は**サイドを取らず手番を捨てる**(ユーザー指摘の『無駄撤退』そのもの)。"
                  "★この順序が逆転したら、確殺を捨てて逃げるようになる = 重大な劣化"))
    R.append(dict(id="RT2", kind="retreat", cat="退避判断:確殺不能なら退避",
        field=(G,), hand=(), pool=(), active_energy=2, active_hp=130,
        bench_extra=((G, 4, 320),), opp_active_id=M.GRIMMSNARL_EX,
        opp_active_energy=2, opp_active_hp=320,
        expect_reason_contains="retreat: escape lethal",
        situation="★RT1 の裏返し。自GX 130/320 で確実に落とされる / ベンチに満タンGX / "
                  "★相手GXは**満タン320 = こちらの180では確殺できない**",
        rationale="★確殺できないなら殴っても相手は落ちず、自分だけ次ターンに落ちて"
                  "**サイド2枚を献上するだけ**。ここは退避(16000)が"
                  "『最大打点だが確殺でない攻撃』(5180)を上回るのが正しい。"
                  "★RT1 と RT2 は**同じ盤面で相手のHPだけが違う**。"
                  "この2件がセットで PASS して初めて『確殺の有無で正しく分岐している』と言える"))
    R.append(dict(id="RT3", kind="retreat", cat="退避判断:退避先の資格",
        field=(G,), hand=(), pool=(), active_energy=2, active_hp=130,
        bench_extra=((MU, 2, 110), (MU, 2, 110)), opp_active_id=M.GRIMMSNARL_EX,
        opp_active_energy=2, opp_active_hp=320,
        expect_reason_not_contains="retreat: escape lethal",
        situation="★退避先がエネ付き Munkidori のみ(×2)。相手GXは満タン=確殺できない。"
                  "★RT2 と**ベンチの中身だけが違う**",
        rationale="★ユーザー指摘の核心:「Munkidori を出しても相手を倒せないので"
                  "退避先にはならない。単に先延ばしにして1サイド献上しただけの無駄撤退」。"
                  "★カード実測: Munkidori の Mind Bend は cost=[5,0](超1+無色1)で、"
                  "本デッキの悪エネでは**永久に撃てない**(エネが2枚付いていても)。"
                  "→ ここで退避してはいけない。RT2 で退避したのは"
                  "『ベンチに殴れるGXが居た』からであって、"
                  "**ベンチに誰か居るから**ではないことを固定する。"
                  "★can_attack_this_turn はエネの**種類を見ず枚数だけ**で判定するため"
                  "Munkidori に True を返す。この要件はその落とし穴への回帰テストでもある"))

    # ============ OG系: Ogerpon 対面(★85回目新設。ユーザー指示) ============
    # ★ユーザー指示:「対おーがぽん戦のアブレーションを作って、対面分析してほしい。
    #   回帰テストも同じように負け対面から作って、負けのシナリオを変えられそうかの
    #   状況を確認してほしい」
    #
    # ★カード実測(cg.api、推測しない):
    #   Teal Mask Ogerpon ex(96) HP210 energyType=1(草)
    #     Myriad Leaf Shower: damage=30 / text="30 more damage for each Energy
    #                         attached to **both** Active Pokémon"
    #   → 打点 = 30 + (両アクティブのエネ合計)×30
    #   マリィ系(646/647/648)は **weakness=1 = 草** なので **×2**。
    #   Munkidori(112)=weakness7 / Froslass(104)=8 / Snorunt(860)=8 → **弱点なし**。
    #
    # ★★これが META_COUNTERPLAY G11「自分の状態量が相手の打点を上げる技」の実体。
    #   実測した被弾表(自分のエネ0の壁を想定):
    #     相手エネ:        1     2     3     4     5
    #     Grimmsnarl(320) 120   180   240   300   360x   ← ★エネ0なら相手e4まで耐える
    #     Munkidori (110)  60    90   120x  150x  180x   ← ★弱点なしで被弾1/3
    #   ★GXにエネを2枚載せる(=Shadow Bullet を撃てる状態)と相手e3で 360 = **即死**。
    #   → 「攻撃できるGXを前に置く」こと自体が Ogerpon 相手には成立しない。
    R.append(dict(id="OG1", kind="attach", cat="Ogerpon:自分の状態量を盛らない",
        field=(G, MU), hand=(DE,), pool=(), targets=("active", ("bench", 0)),
        active_energy=1, opp_active_id=96, opp_active_energy=3,
        expect=MU,
        situation="★Ogerpon対面。自GX(エネ1)がActive / 相手 Teal Mask Ogerpon ex はエネ3。"
                  "★手張り先は Active(GX) と ベンチ Munkidori の2択。"
                  "★GXに載せると被弾が **300(耐える) → 360(即死)** に変わる",
        rationale="★G11(META_COUNTERPLAY): Myriad Leaf Shower は**両アクティブのエネ合計**"
                  "×30。**自分がエネを盛るほど相手の打点が上がる**。"
                  "カード実測: 30+(1+3)×30=150、草弱点×2で **300 < HP320 = 耐える**。"
                  "ここで1枚足すと 30+(2+3)×30=180、×2で **360 >= 320 = 即死**。"
                  "★Munkidori は weakness=7 で**草弱点を持たない**うえ、"
                  "Adrena-Brain(+30)は Ogerpon ex(HP210)を Shadow Bullet 180 で"
                  "確殺するための**必須部品**(G10、s96 で実装済みの経路)。"
                  "→ この局面の手張り先は Munkidori 一択。"
                  "★実測(サンドボックス、_s96_scoped): 全候補が **10000点で同点**、"
                  "reason も汎用の `attach energy` のままで、**脅威計算(G11実装済み)を"
                  "手張り側が一切参照していない**。opp_max_attack_damage は正しく 360 を"
                  "返すのに、その値が装着先の選択に使われていない"))
    R.append(dict(id="OG2", kind="attach", cat="Ogerpon:非弱点の壁を厚くする",
        field=(MU, G), hand=(DE,), pool=(), targets=("active", ("bench", 0)),
        opp_active_id=96, opp_active_energy=2,
        expect_not=MU,
        situation="★Ogerpon対面。**Munkidori が Active**(壁として前に出ている、エネ0)/ "
                  "ベンチに GX。手張り先は Active(Munkidori) と ベンチGX の2択",
        rationale="★OG1 の裏返し。**Active に載せると相手の打点が上がる**"
                  "(Myriad は両アクティブのエネ合計を見るため、"
                  "壁である Munkidori に載せても相手の打点は上がる)。"
                  "★かつ Munkidori の Mind Bend は cost=[5,0](超1+無色1)で"
                  "**悪エネでは永久に撃てない**ので、載せても殴り返せるようにはならない。"
                  "→ **Active(Munkidori)へ載せてはいけない**(expect_not)。"
                  "ベンチのGXに載せれば、相手の打点を上げずに次の攻撃準備ができる"
                  "(Myriad が見るのは**アクティブ同士**のエネだけ)"))

    # ============ DW系: Dawn の3枠サーチ(★85回目新設。ユーザー設計方針) ============
    # ★ユーザー指示:「Dawnをサーチしてくるロジックと、Dawnで、ユキメノコ系、オーロンゲ系で
    #   足りてないものを補って最速でオーロンゲを作れる構成を狙うのをやってもいいのかも」
    #   「進化系を確実に補完する使い方をするべきだし、足りてない枠があるならそれを補うべき。
    #     ★ただ、たねは進化系列が最低1セット揃ってるなら Munkidori を選ぶほうがいい」
    #
    # ★カード実測(cg.api): Dawn(1231) = "Search your deck for a Basic Pokémon,
    #   a Stage 1 Pokémon, and a Stage 2 Pokémon" = **たね1 + 1進化1 + 2進化1 を同時**。
    #   ★枠が違えば競合しないので、「不足枠を埋める」判断を**枠ごとに独立**で出せる。
    #
    # ★実測(サンドボックス、_s96_scoped)での現状:
    #   たね枠   : 1セット揃うと Munkidori 22000 > Impidimp 6000 … ★既に正しい
    #   2進化枠  : GX 27000 "completes Grimmsnarl ex THIS turn" … ★既に正しい
    #   1進化枠  : ★**Froslass が 5000 `take card` の汎用落ち** … ❌ 欠落
    R.append(dict(id="DW1", kind="search", cat="Dawn:たね枠",
        field=(I, Mo, G), hand=(), pool=(I, SN, MU), expect=MU,
        situation="★Dawn のたね枠。**進化系列が1セット完成済**(場に Impidimp/Morgrem/GX)/ "
                  "候補は Impidimp・Snorunt・Munkidori",
        rationale="★ユーザー設計方針:「たねは**進化系列が最低1セット揃ってるなら "
                  "Munkidori を選ぶ**ほうがいい」。★実測では既に満たしている"
                  "(Munkidori 22000 > Snorunt 16000 > Impidimp 6000 "
                  "`route already open, stop`)が、**スコア帯を触ると壊れる**ので固定する。"
                  "★Munkidori は Adrena-Brain(+30)の供給源で、Shadow Bullet 180 では"
                  "届かない HP210 帯(Teal Mask Ogerpon ex 等)を確殺する必須部品(G10)"))
    R.append(dict(id="DW2", kind="search", cat="Dawn:たね枠",
        field=(I,), hand=(), pool=(I, SN, MU), expect_not=SN,
        situation="★Dawn のたね枠。**進化系列が未完成**(場に Impidimp のみ)/ 候補同上",
        rationale="★DW1 の裏返し。1セット揃う**前**は進化の起点を優先すべきで、"
                  "Snorunt(Froslass 用)を先に取るのは順序が違う。"
                  "★expect_not で「Snorunt を取ったら FAIL」を固定する"
                  "(Impidimp と Munkidori はどちらも 23600 で同点のため一意に決まらない。"
                  "84回目の『候補が同点で無意味なテスト』を避けるため否定形にした)"))
    R.append(dict(id="DW3", kind="search", cat="Dawn:1進化枠(★欠落)",
        field=(I, Mo, G, SN), hand=(), pool=(Mo, FR), expect=FR,
        situation="★Dawn の1進化枠。**GX は完成済**で、場の Snorunt が**遊休**"
                  "(進化先が無い)/ 候補は Morgrem と Froslass",
        rationale="★ユーザー設計方針:「**足りてない枠があるならそれを補うべき**」。"
                  "GX ラインは完成しているので Morgrem は不要(実測 5000 "
                  "`route already open, stop`)。一方 Snorunt が場に居るので "
                  "**Froslass は即座に進化できる = 不足ピースそのもの**。"
                  "★実測では **Froslass も 5000 `take card` の汎用落ち**で、"
                  "**2候補が同点**のため先頭(Morgrem)が選ばれている = 欠陥。"
                  "★真因は `search_reach_bonus` の `_KEY_CARD_CANDIDATES` が "
                  "(Impidimp, Morgrem, Grimmsnarl ex, Rare Candy) のみで "
                  "**Snorunt/Froslass を含まない**こと。"
                  "s91 で Munkidori について発見された欠陥(KPT)と**完全に同型**。"
                  "★Ogerpon 対面での価値: Freezing Shroud は**特性持ち全員**に毎チェック10。"
                  "Teal Dance(96)/Wild Growth(Meganium)/Cornerstone Stance(117)は"
                  "全て特性持ちなので刺さり、Ogerpon ex(HP210)を3チェックで "
                  "**Shadow Bullet 180 単独の確殺圏**へ落とす。"
                  "かつ Froslass は weakness=8 で**草弱点なし**(被弾1/3)"))

    # ============ SP系: 進化セットの「最速手」(★85回目新設。ユーザー指示) ============
    # ★ユーザー指示:「それらのパターンそれぞれで、**最速になるよう**回帰テスト作って。
    #   パターン別に作ればいくつかなりませんか?」
    #
    # ★パターンは tools/evolution_set_census.py で機械的に列挙した(場×手札 = 36通り)。
    #   そのうち **最速手が一意に決まるのは29通り**。残り7通りは「不足が2種で
    #   どちらを取ってもよい」ため要件にしない(84回目の『同点で無意味なテスト』回避)。
    #
    # ★29通りを全部書くのは**重複で件数を稼ぐ行為**(規約で禁止)。
    #   判定変数が本質的に異なる代表パターンだけを採る:
    #
    # ★★注意(正直に記録する): **SP1〜SP4 は全ビルドで PASS する**。
    #   84回目の教訓「新しい要件はベースラインが FAIL することを確認する」は
    #   **バグ修正を狙う要件**に対するもので、SP系はそれとは性質が違う:
    #   SP系は「**今すでに正しい最速手が、将来スコア帯を触ったときに壊れるのを検出する**」
    #   ための回帰固定(RT系と同じ位置づけ)。
    #   ★同じ census 由来でも DW3 は**FAIL していた**(=実際に壊れていた)ので、
    #     「census 関連が全部 PASS だから無意味」ということにはならない。
    #   ★スコア帯の変更(§4 #15 で下流に波及)を入れる施策の**安全網**として機能する。
    #
    #     SP1: 場が空 + アメ&GX手札      -> たね1枚で今ターン完成する = たね最優先
    #     SP2: 場にたね + アメ手札        -> GX が一意の不足
    #     SP3: 場に中間                   -> GX が一意の不足(たねを取らない)
    #     SP4: GX 完成済 + 2セット目      -> ★完成後も次のセットを追う(2-2-2 維持)
    #   ★SP1/SP2/SP3 は「不足が一意のとき、それを最優先で取るか」を段階別に見る。
    #   ★SP4 は既存要件が全く見ていない「**完成後**」の挙動。
    R.append(dict(id="SP1", kind="search", cat="進化セット:最速(たね起点)",
        field=(), hand=(RC, G), pool=(I, MU, RC), expect=I,
        situation="★場が**空** / 手札に **Rare Candy と Grimmsnarl ex** / "
                  "候補は Impidimp・Munkidori・Rare Candy。"
                  "★たねを1枚置ければ**次ターンにアメで一気に GX** = 最速",
        rationale="★census 実測(場=[] 手札=[アメ,GX]): 不足は **[Impidimp] の1種のみ**。"
                  "Stage1/Stage2 は場に進化元がないと出せないので**たねが全ての起点**"
                  "(既存 route_turns の Codex 監査でも確認済み)。"
                  "★アメを重ねて取っても場が空では撃てず、Munkidori はこの局面では"
                  "進化を1ターンも縮めない。**Impidimp が一意の最速手**"))
    R.append(dict(id="SP2", kind="search", cat="進化セット:最速(GX不足)",
        field=(I,), hand=(RC,), pool=(G, I, MU), expect=G,
        situation="★場に Impidimp / 手札に **Rare Candy** / 候補は GX・Impidimp・Munkidori。"
                  "★GX さえ取れば**今ターン中にアメで完成**",
        rationale="★census 実測(場=[Impidimp] 手札=[アメ]): 不足は **[GX] の1種のみ**。"
                  "アメは既に手札にあり、たねも場にいるので、"
                  "**GX を取れば即完成**(残りの2枚は不要)。"
                  "★2枚目の Impidimp を取ると1ターン遅れる = 最速でない"))
    R.append(dict(id="SP3", kind="search", cat="進化セット:最速(中間あり)",
        field=(Mo,), hand=(), pool=(G, I, RC), expect=G,
        situation="★場に **Morgrem**(中間)のみ / 手札は空 / 候補は GX・Impidimp・アメ",
        rationale="★census 実測(場=[Morgrem] 手札=[]): 不足は **[GX] の1種のみ**。"
                  "中間が既に場にいるので**アメは不要**(アメは『たね→2進化』を飛ばす札で、"
                  "中間からは普通に進化できる)。"
                  "★アメやたねを取るのは遠回り = 最速でない。"
                  "★SP2 との違いは『アメを持っているか』ではなく"
                  "**進化のどの段階まで場に出ているか**"))
    R.append(dict(id="SP4", kind="search", cat="進化セット:2セット目(2-2-2維持)",
        field=(I, Mo, G), hand=(), pool=(G, RC, I), expect=G,
        situation="★**GX が既に1体完成**(場に Impidimp/Morgrem/GX)/ 手札は空 / "
                  "候補は GX・アメ・Impidimp。★**2セット目**の不足を追えるか",
        rationale="★ユーザー提案の狙い:「系統の最大進化が何体いて、リストが分かれば、"
                  "**次の1セットに何が足りないか**がわかる」「**2-2-2 が維持できる**」。"
                  "★census 実測(場=[Impidimp,Morgrem,GX] 手札=[]): complete=1 で、"
                  "**次のセットの不足は [GX]**(場の Impidimp/Morgrem が2セット目の素材)。"
                  "★既存 `grimmsnarl_route_turns` は『次の1体への到達ターン』しか見ないため、"
                  "**完成後に何を追うべきか**を表現できなかった。"
                  "★Munkidori(22000)が上回るのは正しい設計だが、"
                  "**この要件では Munkidori を候補から外して**"
                  "『2セット目の不足を認識できるか』だけを測る"
                  "(Munkidori 優先そのものは DW1 で別途固定済み)"))

    # ============ DN系: Dawn が勝つ/負ける局面(★85回目新設。ユーザー指示) ============
    # ★ユーザー指示:「Dawn が**負けるパターンも適切であれば残しておくべき**で、
    #   この場合は、**Dawn が勝つということが検証できればいい**と思ってます」
    #
    # ★ユーザー指摘(スケーリングの根拠):「Dawn も他サーチ系と同じなので、
    #   **必要な札が多ければ多いほどボーナスがかかるべき**では?」
    #   → 他のサーチ系は search_reach_bonus() で不足の大きさに比例した加点を得るのに、
    #     Dawn だけ固定値だった。1枚で3枚取れる札なので**最も比例させるべき**。
    #
    # ★DN1 = Dawn が**勝つ**べき局面 / DN2・DN3 = Dawn が**負ける**べき局面。
    #   3件セットで「昇格させすぎていないか」を両側から挟む。
    #   ★s98 実測で Dawn が一度も選ばれなかったとき、私は「空振り」と誤読したが、
    #     検証に使った局面が**Dawn が負けて当然のもの**(ベンチ危機/即完成)だった。
    #     局面を正しく選び直すと**既に勝っている**(DN1)。
    R.append(dict(id="DN1", kind="search", cat="Dawn:勝つべき局面",
        field=(I, Mo, G, MU), hand=(), pool=(M.DAWN, RC, Mo), expect=M.DAWN,
        situation="★**ベンチ充足**(危機ではない)/ **GX は完成済**で即完成の必要なし / "
                  "2セット目は『たね(Impidimp)だけ』あり中間とGXが不足 / "
                  "候補は Dawn・Rare Candy・Morgrem",
        rationale="★Dawn の出番はここ:「ベンチは足りている / 即完成もできない / "
                  "**不足が複数枠にまたがる**」局面。Dawn は1枚で"
                  "**たね1+1進化1+2進化1 を同時**に取る(カードテキスト実測)ので、"
                  "単札サーチ(Morgrem/アメ)より埋まる枠数が多い。"
                  "★実測: 単札側は `route already open, stop`(5000)まで落ちるのに対し、"
                  "Dawn は複数枠を埋められるので勝つ。"
                  "★ユーザー指示『Dawn が勝つということが検証できればいい』"))
    R.append(dict(id="DN2", kind="search", cat="Dawn:負けるべき局面(ベンチ危機)",
        field=(), hand=(), pool=(M.DAWN, I, MU), expect_not=M.DAWN,
        situation="★**場が空 = ベンチ危機** / 候補は Dawn・Impidimp・Munkidori",
        rationale="★**Dawn が負けるのが正しい**局面(ユーザー指示で明示的に残す)。"
                  "ベンチ危機の 23600 帯は『たねを**場に置く**』ための緊急分岐だが、"
                  "**Dawn は手札に加えるだけでベンチは埋まらない**。"
                  "ここで Dawn を優先すると **LC-BENCH-EMPTY**(実測28件の主要敗因)が"
                  "増える。★Dawn のスコア上限を 23000 に置いた根拠がこれ"
                  "(ベンチ危機帯 23600 の直下に留める)"))
    R.append(dict(id="DN3", kind="search", cat="Dawn:負けるべき局面(ボトルネック)",
        field=(MU, MU, I), hand=(), pool=(M.DAWN, Mo, RC), expect=Mo,
        situation="★ベンチ充足 / 場に Impidimp(中間とGXが不足)/ "
                  "候補は Dawn・Morgrem・Rare Candy",
        rationale="★これも **Dawn が負けるのが正しい**。Morgrem は "
                  "`unblocks Grimmsnarl ex next turn`(24000)= **ボトルネックそのもの**で、"
                  "1枚取れば次ターンに GX へ到達する。"
                  "Dawn は3枚くれるが**進化は次ターン以降**なので、"
                  "『今すぐ詰まりを外す単札』の方が速い。"
                  "★DN1 との違いは **GX が完成しているか**"
                  "(未完成ならボトルネック解消が最優先 / 完成済なら複数枠を埋める価値が勝つ)"))

    # ============ L系: 実際の敗北要因(敗因センサスの大分類) ============
    R.append(dict(id="L1", kind="search", cat="敗北要因:場切れ",
        field=(), hand=(), pool=(POF, I, RC), expect=POF,
        situation="★場が完全に空(BENCH_OUT 直前) / 山に Poffin と種",
        rationale="敗因分類 BENCH_OUT。Poffin なら2体同時に置けるので"
                  "種1体より復帰が速い"))
    R.append(dict(id="L2", kind="search", cat="敗北要因:お祭り温度",
        field=(G,), hand=(), pool=(GYM, MU, RC), expect=GYM,
        situation="★相手が Festival Grounds を設置(Dipplin が2回攻撃してくる)",
        rationale="★実戦敗北(いせえび戦)。相手ベンチ5体で 20x5=100 → 草弱点x2 → "
                  "2回で400 = HP320 の GX が即死。スタジアムは1枚しか置けないので "
                  "Gym で上書きすれば2回攻撃の条件が消える(G7)",
        stadium=(1245,)))

    # ============ S系: 2段サーチ(★ユーザー指定の重点領域) ============
    # Petrel = トレーナーズ確定サーチ。**ポケモンは取れない**ので、
    # Munkidori(Poké Pad 経由)や 種(Poffin 経由)へは**2段**でしか届かない。
    R.append(dict(id="S1", kind="search", cat="2段サーチ",
        field=(G,), hand=(), pool=(PAD, RC, GYM), expect=PAD,
        situation="★Petrel で引く候補に Poké Pad / Munkidori が場に0体",
        rationale="★Munkidori を取れる唯一の経路は Poké Pad。"
                  "Petrel→Poké Pad→Munkidori の2段連鎖。旧実装は Poké Pad に "
                  "TO_HAND 分岐が無く、候補にあっても97%取らなかった"))
    R.append(dict(id="S2", kind="search", cat="2段サーチ",
        field=(), hand=(), pool=(POF, PAD, RC), expect=POF,
        situation="★場が空 / Petrel の候補に Poffin と Poké Pad の両方",
        rationale="Poffin は**ベンチに直接2体出す**が、Poké Pad は**手札に1枚**。"
                  "場が空の緊急時は設置速度で Poffin が優る"))
    # ★82回目(ユーザー指示): S3 は「条件次第で確かに変わる」ので**条件付きに分割**した。
    #   「Gym は毎ターン使えるので、**Gym で補えるなら Gym が正しい**のでは。
    #     (Poké Pad は Munkidori を優先度高く引くべきです。**それしか経路がない**ので)」
    #   → KG がこの判断を裏づける: 112(Munkidori) の reach は [1097, 1152, 1231] で
    #     Gym(1259) は**含まれない**(マリィ系ではないため)。一方 647(Morgrem) の
    #     reach には 1259 が含まれる。つまり「Gym で届くか」が分岐条件そのもの。
    R.append(dict(id="S3", kind="search", cat="2段サーチ",
        field=(Mo,), hand=(), pool=(PAD, GYM), expect=GYM, stadium=(),
        situation="★Gym が場に**未設置** / 欲しいのがマリィ系 / 候補は Poké Pad と Gym",
        rationale="★ユーザー判断: Gym は毎ターン使える継続エンジンなので、"
                  "**Gym で補えるなら Gym が正しい**。KG: 647 の reach に 1259 が含まれる。"
                  "Pad は1回きりなので、Gym で届く対象に Pad を使うのは経路の浪費"))
    R.append(dict(id="S4", kind="search", cat="2段サーチ",
        field=(Mo,), hand=(), pool=(PAD, GYM, MU), expect=MU,
        situation="★候補に Munkidori 本体がある / Pad と Gym も候補",
        rationale="★ユーザー判断:「Poké Pad は Munkidori を優先度高く引くべき。"
                  "**それしか経路がない**ので」。KG: 112(Munkidori) の reach は "
                  "[1097 Stretcher, 1152 Pad, 1231 Dawn] で **Gym(1259) は含まれない**。"
                  "本体が直接取れるなら1段で済むので最優先"))

    # ============ B系: Boss の使い方(★ユーザー指定の重点領域) ============
    # Boss = 相手ベンチを強制的にバトル場へ。**打つべき局面/打ってはいけない局面**がある。
    R.append(dict(id="B1", kind="play", cat="Boss", boss="lethal",
        field=(G,), hand=(M.BOSS, DE), pool=(), expect=M.BOSS,
        situation="★相手ベンチに Shadow Bullet 圏(HP<=180)の獲物 / 自GXが攻撃可能",
        rationale="引きずり出して確実に1プライズ。Boss は"
                  "「呼んで倒せる」ときにだけ価値がある"))
    # ★82回目(ユーザー指示): B2 を「GX をアクティブにできるか」で2分割した。
    #   「自分のアクティブが GX ではないのに Boss がある場合は、**GX がアクティブに
    #     できる(エネ付けて逃げることができるなど)場合は Boss を使う判定でいい**。
    #     **GX アクティブにできる要素がない場合は、Boss は温存**では」
    R.append(dict(id="B2", kind="play", cat="Boss", boss="cannot_attack",
        field=(Mo, G), hand=(M.BOSS, DE), pool=(), active_energy=1,
        bench_energy={0: 2}, expect=M.BOSS,
        situation="★アクティブは Morgrem だが、ベンチに攻撃コスト充足の GX がいて"
                  "アクティブに逃げエネがある(=GX を前に出せる)",
        rationale="★ユーザー判断: GX をアクティブにできるなら Boss を使ってよい。"
                  "引きずり出す→逃げて GX を前に→Shadow Bullet で刈る、が成立する"))
    R.append(dict(id="B3", kind="play", cat="Boss", boss="cannot_attack",
        field=(Mo,), hand=(M.BOSS, DE), pool=(), expect_not=M.BOSS,
        situation="★アクティブが Morgrem のみで、GX を前に出す要素が何も無い"
                  "(ベンチに GX なし・逃げエネなし)",
        rationale="★ユーザー判断:「GX アクティブにできる要素がない場合は Boss は温存」。"
                  "★80回目の防御Boss棄却の機序: 撃てないのに引きずり出すと"
                  "相手の壁を退かすだけで **180打点の逸失**になる。"
                  "★expect_not = この手を選んだら FAIL(否定形の期待値。82回目新設)"))

    # ============ BS系: Boss/マチスを「サーチで拾えるか」(★84回目、ユーザー指定) ============
    # ★ユーザー指示(2026-08-16):「実際にこれで勝てる盤面を作ったうえで、シミュレータで
    #   回帰テストしたほうが良いのでは。**特に Boss とマチスは回帰テストしっかり**して
    #   おくほうが、**勝敗にダイレクトに影響**します。上位層も Boss をいかに使うかという
    #   話をしていて、プレイヤー名にも **Boss all you need** というプレイヤーがいるくらい
    #   なので、これはかなり示唆的です。マチスもある意味同じだと思ってます」
    #
    # ★B系(既存)は Boss の **PLAY** 側 = 「手札にある Boss を撃つか」のテスト。
    #   ここで足すのは **TO_HAND** 側 = 「**そもそも手札に持ってくるか**」のテスト。
    #   §4 #44 の欠陥(PLAY 側に完成した判定があるのに、そこへ至る経路が無い)は
    #   B系では検出できない。
    #
    # ★84回目の実測が示した問題: s87 で Boss の TO_HAND 分岐を足したが、条件が
    #   厳しすぎて **30回提示されて30回とも見送り**(実質未発火)だった。
    #   publicScore がほぼ動かなかったのは「効かなかった」のではなく「発動しなかった」ため。
    #   → **発火することを回帰テストで固定する**。
    R.append(dict(id="BS1", kind="search", cat="Boss:サーチ経路", boss="lethal",
        field=(G, I, Mo), hand=(), pool=(MU, M.BOSS, RC), expect=M.BOSS, my_prize=1,
        situation="★★残サイド1 / 相手ベンチに確殺できる獲物 / 自GXは攻撃可能 / "
                  "候補は Munkidori(22000)と Boss = **このKOで勝ち切れる**配置",
        rationale="★ユーザー指摘(§4 #44):「EX は2打点なので、Petrel で Boss を"
                  "サーチしてきたらこっちの勝ちなのに、Boss をサーチしていないので、"
                  "ぎりぎりで負けてます」。PLAY 側は boss_lethal_bench_target_exists で"
                  "40000 を持つのに TO_HAND は汎用5000に落ちていた。"
                  "★呼んで**倒せる**ときだけ価値がある(ユーザー:「きちんとサイドが"
                  "取れそうな見込みがあるときに使うのでは?」)"))
    R.append(dict(id="BS2", kind="search", cat="Boss:サーチ経路",
        field=(Mo,), hand=(), pool=(M.BOSS, RC), expect_not=M.BOSS,
        situation="★相手ベンチに獲物がいない(既定の相手=エネ0 Munkidori のみ) / "
                  "自分も Morgrem だけで確殺手段が無い",
        rationale="★ユーザー指摘:「相手ベンチにEXがいるなら使うとかだと**条件が逆に"
                  "緩すぎない?** その利用は意味があるの?」→ **倒せないなら拾っても無意味**。"
                  "既存の防御Boss が『94%が守れずKO・機会費用 -1.147』で否決されたのと同型。"
                  "★expect_not = これを選んだら FAIL"))
    R.append(dict(id="BS3", kind="search", cat="マチス:サーチ経路",
        field=(G, I, Mo), hand=(), pool=(MU, M.LT_SURGE_BARGAIN, RC),
        expect=M.LT_SURGE_BARGAIN, my_prize=1,
        situation="★自分の残サイド1枚 / 候補は Munkidori(22000)とマチス "
                  "★マチスが実際に昇格しないと勝てない配置",
        rationale="★PLAY 側は `_my_prize <= 1` で **41000**(=撃った瞬間に取り切って勝ち。"
                  "Boss の 40000 より上)を持つのに、TO_HAND に分岐が無く汎用5000だった。"
                  "実測 14/14 が素通り。★攻撃を介さないので**壁(Rock Inn 等)で"
                  "止められていても通る**確定フィニッシャー。"
                  "拾えれば勝ちなので最優先で取るべき"))

    # ============ K系: サーチKGのエッジ検証(★82回目、ユーザー指定) ============
    # ユーザー指示:「サーチに関しては、グラフナレッジ作ってもらってると思いますので、
    #   **それぞれのエッジとノードから正しくサーチできるかの要件別に1つ試験ケース**が
    #   できると思ってます」
    #
    # ★KG の実体: tools/_search_kg.json の decks.luca_grimmsnarl.reach
    #   reach[target] = [そのターゲットを取れる searcher の一覧] (逆引き)
    #   646(Impidimp) <- [1086 Poffin, 1097 Stretcher, 1152 Pad, 1231 Dawn, 1259 Gym]
    #   860(Snorunt)  <- [1086, 1097, 1152, 1231]
    #   112(Munkidori)<- [1097, 1152, 1231]   ★Poffin(1086) は無い = HP110 で対象外
    #   648(GX)       <- [1097, 1231, 1259]   ★Pad(1152) は無い = ルールボックス除外
    #
    # ★ここで検証するのは「**KG が表明した制約を実装が守っているか**」。
    #   KG に無いエッジを実装が使っていたら、それは推測実装のバグ(§4 #11型)。
    R.append(dict(id="K1", kind="search", cat="KGエッジ:Poffin制約",
        field=(), hand=(), pool=(POF, MU), expect=POF,
        situation="★場が空 / 候補は Poffin と Munkidori",
        rationale="KG: 112(Munkidori) の reach に 1086(Poffin) は**無い**"
                  "(HP110 > 70 で Poffin の対象外)。Poffin は種2体を直接ベンチに置くので"
                  "場が空なら Poffin が優る。実測: ベンチアウト28件中 BO-HAD-DIRECT-FILL"))
    R.append(dict(id="K2", kind="search", cat="KGエッジ:ルールボックス除外",
        field=(Mo,), hand=(), pool=(PAD, G), expect=G,
        situation="★候補に Poké Pad と GX / 場に Morgrem",
        rationale="KG: 648(GX) の reach に 1152(Poké Pad) は**無い**"
                  "(ルールボックス持ちは Pad で取れない)。GX を直接取れるなら"
                  "間接手段(Pad)より優先する。★Pad で GX を取ろうとしたら実装バグ"))
    R.append(dict(id="K3", kind="search", cat="KGエッジ:Gym の到達範囲",
        field=(I, I), hand=(), pool=(GYM, MU), expect=GYM, stadium=(),
        situation="場に Impidimp 2体(ベンチ危機ではない) / Gym 未設置 / 候補は Gym と Munkidori",
        rationale="KG: 1259(Spikemuth Gym) は 646/647/648(マリィ系)を毎ターン取れるが、"
                  "112(Munkidori) は**取れない**(マリィ系ではない)。"
                  "Gym は継続サーチエンジンなので単発の Munkidori より価値が高い。"
                  "★82回目に修正(Codex 指摘): 元は場に Impidimp 1体=ベンチ0 で書いていたが、"
                  "**ベンチ0ならベンチに直接置ける Munkidori の方が速い**ので期待値が誤りだった。"
                  "Gym の継続価値を問う要件なので、ベンチ危機でない盤面に変更した"))

    # ============ BO系: ベンチアウト機序(★82回目、実測に基づく) ============
    # ★根拠は tools/benchout_forensics.py の実測(719 replay / オーロンゲの負け28件):
    #   BO-DECK-HAD-BASIC     16 (57.1%)  掘れなかった
    #   BO-HAD-TWO-STEP        7 (25.0%)  ★二段階コール失敗(ユーザー仮説の本体)
    #   BO-HAD-BASIC-IN-HAND   5 (17.9%)  手札に種があったのに置かず
    #   BO-DECK-EXHAUSTED      0 ( 0.0%)  ★撲滅不能な床は**ゼロ**
    # ユーザー:「ベンチアウトは撲滅できるはず」→ 実測で支持された(床が0件)。
    R.append(dict(id="BO1", kind="search", cat="ベンチアウト:二段階コール",
        field=(I,), hand=(PET,), pool=(POF, RC, GYM), expect=POF,
        situation="★ベンチ0 / 手札に Petrel(トレーナーズサーチ) / 山に Poffin",
        rationale="★実測 BO-HAD-TWO-STEP 7件(オーロンゲ負けの25.0%)。"
                  "Petrel はトレーナーズしか取れないので Poffin 経由でしか種に届かない。"
                  "KG: 1086(Poffin) の reach は [1219 Petrel] のみ = この2段が唯一路。"
                  "ベンチ0では Poffin を最優先で拾わなければ次ターン敗北しうる"))
    R.append(dict(id="BO2", kind="search", cat="ベンチアウト:Stretcher経由",
        field=(I,), hand=(), pool=(M.NIGHT_STRETCHER, RC, GYM),
        expect=M.NIGHT_STRETCHER, opp_threat=True, discard=(I,),
        situation="★ベンチ0 / トラッシュに種がある(★86回目に discard=(Impidimp,) を"
                  "明示。従来はフィクスチャがトラッシュを空のままにしており、本線の"
                  "ガード(トラッシュに種がある時のみ)が正しく効いて FAIL していた) / "
                  "候補に Night Stretcher",
        rationale="★実測: BO-HAD-TWO-STEP の内訳で Night Stretcher が最多(6件)。"
                  "KG: 646/860/112 いずれの reach にも 1097(Stretcher) が含まれる"
                  "(src=discard)。トラッシュに種が落ちていれば最速の復帰路"))

    return R


# ---------------------------------------------------------------- 実行
def run_case(M, req):
    """要件の状況を決定論的に再現し、(選ばれたカード, 全候補のスコア明細) を返す。

    ★ユーザー指示「当然**実動作はサンドボックスで見れる**ようにしてね。
      **決定論的に確認して、その結果を残す**ようにすべきです」
    → 選択結果だけでなく **各候補の score と reason を全部返す**。
      これをそのままレポート/ログに残せば、なぜその手を選んだかが後から追える。
    """
    Mon, PS, Obs, Sel, Opt = _mk_env(M)
    field = req["field"]
    if req["kind"] == "promote":
        # ★83回目: 昇格判断はKO直後等で「自分のActiveが不在」の局面を再現する必要がある
        #   ため、field全体をベンチ候補として扱う(field[0]をActiveへ吸わせない)。
        me = PS(req["hand"], None, [Mon(c) for c in field])
    else:
        me = PS(req["hand"],
                Mon(field[0]) if field else None,
                [Mon(c) for c in field[1:]])

    # ★85回目(kind="retreat"): ベンチ個体を (cardId, energies, hp) で明示的に足す。
    #   退避の判断は「ベンチに**何が・どれだけのエネとHPで**居るか」が判定変数なので、
    #   field(カードIDだけ)では表現できない。
    for _c, _e, _h in (req.get("bench_extra") or ()):
        _m = Mon(_c, e=_e)
        _m.hp = _h
        me.bench.append(_m)

    # 相手の盤面: Boss 系の要件はベンチに「獲物」を置く必要がある
    boss_mode = req.get("boss")
    if boss_mode:
        opp_bench = [Mon(M.MUNKIDORI, e=1)]        # HP110 = Shadow Bullet 圏の獲物
        op = PS((), Mon(M.GRIMMSNARL_EX, e=2), opp_bench)
    elif req.get("opp_active_id") is not None:
        # ★83回目(promote_lethal_gate): 昇格判断(kind="promote")用。相手の脅威を
        #   カード種(handCount依存技を含む)+手札枚数で明示できるようにした。
        op = PS((), Mon(req["opp_active_id"], e=req.get("opp_active_energy", 1)), ())
        if req.get("opp_hand_count") is not None:
            op.handCount = req["opp_hand_count"]
    elif req.get("opp_threat"):
        # ★82回目: 「相手に殴られる状況」を要件で明示できるようにした。
        #   既定の相手はエネ0の Munkidori(打点0)なので、危機判定が偽になるのが正しい。
        #   危機を問う要件では**武装した GX(Shadow Bullet 180)**を立てる。
        op = PS((), Mon(M.GRIMMSNARL_EX, e=2), ())
    else:
        op = PS((), Mon(M.MUNKIDORI), ())

    # 自分のアクティブにエネを載せるか(=今すぐ攻撃できるか)を要件で切り替える
    if boss_mode == "lethal" and me.active:
        me.active[0].energies = [7, 7]
    # ★82回目: 手張り要件でベンチ個体に既存エネを持たせる(P4「もう1枚あるか」の検証用)
    for _k, _n in (req.get("bench_energy") or {}).items():
        if 0 <= _k < len(me.bench):
            me.bench[_k].energies = [7] * _n
    for _n in ([req["active_energy"]] if req.get("active_energy") is not None else []):
        if me.active:
            me.active[0].energies = [7] * _n

    # ★84回目: 残サイド枚数を要件で指定できるようにした(既定は6枚)。
    #   マチス(Lt. Surge's Bargain)は残サイド枚数で価値が激変する
    #   (残1 = 撃てば勝ち = 41000 / それ以外はほぼ撃たない 400)ため、
    #   終盤局面を再現できないとサーチ側の要件が書けない。
    if req.get("my_prize") is not None:
        me.prize = me.prize[:req["my_prize"]]
    if req.get("opp_prize") is not None:
        op.prize = op.prize[:req["opp_prize"]]

    # ★86回目(勝ち筋ループC が BO2 の FAIL を追って発見): **トラッシュを指定できなかった**。
    #   BO2 は状況説明に「★ベンチ0 / **トラッシュに種がある**」と書いていながら、
    #   PS.discard は常に [] のままだったため、本線の
    #   `search: Night Stretcher (bench crisis, basic in discard)`(23800)が
    #   **正しくガードされて発火せず**、Rare Candy(14000)が選ばれて FAIL していた。
    #   ★これは**エージェント側のバグではなくフィクスチャ側の欠落**である。
    #   実際、トラッシュに Impidimp を1枚置くと 23800 が選ばれ、要件どおり PASS する
    #   (86回目にサンドボックスで実測確認)。
    #   ★教訓: 要件の「状況」に書いた前提は、**必ず盤面として再現できねばならない**。
    #   再現手段が無い前提を書くと「直すべきコードが無いのに FAIL する」偽の要件になる。
    if req.get("discard"):
        me.discard = [_Card(c) for c in req["discard"]]

    # ★85回目(kind="retreat" 新設に伴い追加、ユーザー提案「サンドボックスで盤面を
    #   再現してサイキ(回帰)テストの項目にしてもいい」): 退避の判断は**HPが判定変数**
    #   (瀕死のActiveを、満タンのベンチ個体と入れ替えるか)なので、HPを指定できないと
    #   要件が書けない。既定は満タンのままなので既存要件の挙動は一切変わらない。
    if req.get("active_hp") is not None and me.active:
        me.active[0].hp = req["active_hp"]
    for _k, _hp in (req.get("bench_hp") or {}).items():
        if 0 <= _k < len(me.bench):
            me.bench[_k].hp = _hp
    if req.get("opp_active_hp") is not None and op.active:
        op.active[0].hp = req["opp_active_hp"]

    stadium = req.get("stadium", (M.SPIKEMUTH_GYM,)) if req["kind"] == "search" else ()
    obs = Obs(me, op, stadium)
    s = Sel(); s.minCount = 1; s.maxCount = 1

    if req["kind"] == "search":
        s.context = M.SelectContext.TO_HAND
        s.deck = [_Card(c) for c in req["pool"]]
        s.option = [Opt(M.OptionType.CARD, i, M.AreaType.DECK) for i in range(len(req["pool"]))]
        cands = req["pool"]
    elif req["kind"] == "attach":
        # ★82回目追加(ユーザー指示):「P3は副作用少なければ ATTACH_TO 用の kind を足す
        #   方向で特定できるようにすべきでは。**エネルギー手張り問題は地味に大きそう**」
        #
        # ★実測で確定した ATTACH の契約(main.py の attached_card_from_hand / in_play_pokemon
        #   の docstring に記録されている実測値。推測で組まない):
        #     area=HAND(2) + index=手札位置        -> 装着**元**カード(エネ/どうぐ)
        #     inPlayArea(4=ACTIVE / 5=BENCH) + inPlayIndex -> 装着**先**ポケモン
        #     playerIndex は常に None(暗黙的に自分の場)
        #
        # ★手張りは「どのカードを出すか」ではなく「**どのポケモンに付けるか**」の判断。
        #   よって候補は手札ではなく**場のポケモン**を列挙する(req["targets"])。
        #   これが search/play の kind では測れなかった理由(P3 が未定義だった原因)。
        s.context = M.SelectContext.MAIN
        s.option = []
        cands = []
        # req["targets"] = ((area, index), ...) の順で場のポケモンを指す
        # area: "active" -> ACTIVE / ("bench", k) -> BENCH の k 番目
        for spec in req["targets"]:
            if spec == "active":
                tgt, area, idx = me.active[0], M.AreaType.ACTIVE, 0
            else:
                k = spec[1]
                tgt, area, idx = me.bench[k], M.AreaType.BENCH, k
            o = Opt(M.OptionType.ATTACH, req.get("energy_hand_index", 0), M.AreaType.HAND)
            o.inPlayArea, o.inPlayIndex = area, idx
            s.option.append(o)
            cands.append(tgt.id)
    elif req["kind"] == "promote":
        # ★83回目(promote_lethal_gate): KO後の後継アクティブ選択・SWITCH解決の
        #   候補は全員ベンチ(area=BENCH, playerIndex=自分)。in_play_pokemon()の
        #   area+index規約(playerIndex明示)に合わせる。
        s.context = M.SelectContext.TO_ACTIVE
        s.option = []
        cands = []
        for k in range(len(me.bench)):
            o = Opt(M.OptionType.CARD, k, M.AreaType.BENCH)
            o.playerIndex = 0  # yourIndex固定(_mk_env)
            s.option.append(o)
            cands.append(me.bench[k].id)
    elif req["kind"] == "retreat":
        # ★85回目新設(ユーザー提案): 退避の判断そのものを測る kind。
        #   ★これまで RETREAT を測る手段が無く、「実装は正しく退避を選ぶのか」を
        #     要件として固定できなかった。
        #
        # ★**退避と攻撃を同じ土俵に並べる**のが要点。RETREAT 単体のスコアを見ても
        #   意味がない(16000 を返しても、攻撃が 20180 なら握りつぶされる)。
        #   実戦3件で「退避すべきなのに退避しない」と誤認したのは、まさに
        #   単体スコアだけ見て**競合を見なかった**ため。
        #   → 候補は「RETREAT + 自Activeの全攻撃」とし、**どれが最上位か**を問う。
        s.context = M.SelectContext.MAIN
        s.option = []
        cands = []
        o = Opt(M.OptionType.RETREAT, 0, M.AreaType.ACTIVE)
        s.option.append(o)
        cands.append("retreat")
        _static = _attack_ids_of(M, me.active[0].id) if me.active else ()
        for _ai, _aid in enumerate(_static):
            _o = Opt(M.OptionType.ATTACK, _ai, M.AreaType.ACTIVE)
            _o.attackId = _aid
            s.option.append(_o)
            cands.append(f"attack:{_aid}")
    else:
        s.context = M.SelectContext.MAIN
        s.option = [Opt(M.OptionType.PLAY, i, M.AreaType.HAND) for i in range(len(req["hand"]))]
        cands = req["hand"]
    obs.select = s

    detail = []
    best = (-10 ** 9, None)
    for c, o in zip(cands, s.option):
        try:
            sc, reason = M.score_option(obs, o)
        except Exception as e:
            sc, reason = -10 ** 9, f"ERR {type(e).__name__}: {e}"
        detail.append((c, sc, reason))
        if sc > best[0]:
            best = (sc, c)
    detail.sort(key=lambda x: -x[1])
    return best[1], detail


def check_uniqueness(M, reqs):
    """★重複検出: 判定に効く変数の組が同じ要件が2つ以上ないか。"""
    seen, dups = {}, []
    for r in reqs:
        marnie = tuple(sorted(c for c in r["field"]
                              if c in (M.IMPIDIMP, M.MORGREM, M.GRIMMSNARL_EX)))
        key = (r["kind"], marnie,
               M.GRIMMSNARL_EX in r["field"] or M.GRIMMSNARL_EX in r["hand"],
               M.RARE_CANDY in r["hand"],
               tuple(sorted(r["pool"])), tuple(sorted(r.get("stadium", ()))),
               len(r["field"]),
               # ★82回目追加: kind="attach" は**盤面のエネ状況**が判定変数そのもの。
               #   P3(Munkidori 0エネ)と P4(Munkidori 1エネ)は盤面が同一でも
               #   期待される手が逆になるので、これを鍵に含めないと誤って重複判定される。
               tuple(sorted((r.get("bench_energy") or {}).items())),
               r.get("active_energy"),
               tuple(r.get("targets", ())),
               # ★相手が武装しているか(=危機判定の入力)も判定変数
               bool(r.get("opp_threat")),
               # ★85回目追加(kind="retreat"): 退避判断は **HP と ベンチの中身** が
               #   判定変数そのもの。RT1(相手残90=確殺できる)と RT2(相手満タン=
               #   確殺できない)は field/pool が同一でも**期待される手が逆**になるし、
               #   RT2 と RT3 は**ベンチの中身だけ**が違う。これらを鍵に含めないと
               #   「等価な重複」と誤検出される(実際に RT2/RT3 が誤検出された)。
               r.get("active_hp"), r.get("opp_active_hp"),
               tuple(r.get("bench_extra") or ()),
               tuple(sorted((r.get("bench_hp") or {}).items())),
               # ★85回目追加(OG系): **相手が誰か**は判定変数そのもの。
               #   P3(相手=既定のMunkidori)と OG2(相手=Teal Mask Ogerpon ex)は
               #   自陣の盤面が同じでも**期待される手が逆**になる
               #   (Ogerpon は Myriad Leaf Shower が両アクティブのエネ合計を見るため、
               #    Active への手張りが相手の打点を上げる)。
               #   これを鍵に含めないと「等価な重複」と誤検出される(実際に検出された)。
               r.get("opp_active_id"), r.get("opp_active_energy"),
               r.get("opp_hand_count"))
        if key in seen:
            dups.append((r["id"], seen[key]))
        else:
            seen[key] = r["id"]
    return dups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("agent")
    ap.add_argument("--md", action="store_true", help="Markdown で出力(レポート用)")
    ap.add_argument("--verbose", action="store_true", help="PASS したケースも実動作ログを出す")
    a = ap.parse_args()
    M = load_agent(a.agent)
    NAME = {M.IMPIDIMP: "Impidimp", M.MORGREM: "Morgrem", M.GRIMMSNARL_EX: "GrimmsnarlEX",
            M.MUNKIDORI: "Munkidori", M.RARE_CANDY: "RareCandy", M.POKE_PAD: "PokePad",
            M.BUDDY_BUDDY_POFFIN: "Poffin", M.SPIKEMUTH_GYM: "SpikemuthGym",
            M.PETREL: "Petrel", 7: "DarkEnergy", None: "(定義しない)"}

    def nm(c):
        return NAME.get(c, str(c))

    reqs = build_requirements(M)
    dups = check_uniqueness(M, reqs)
    rows, npass, nfail, nskip = [], 0, 0, 0
    for r in reqs:
        got, detail = run_case(M, r)
        # ★82回目新設: expect_not = 「この手を選んだら FAIL」の否定形の期待値。
        #   ユーザー指摘の B2 のように「やってはいけないことは言えるが、
        #   代わりに何をすべきかは一意に決まらない」局面を**取りこぼさず**テストする。
        #   従来は expect=None(未定義)にするしかなく、実際に悪手を選んでいても
        #   FAIL にならず見逃していた。
        # ★85回目新設(kind="retreat"): 期待値を**カードIDではなく reason 文字列**で問う。
        #   退避判断は「どのカードを選ぶか」ではなく「退避と攻撃のどちらが上位か」なので、
        #   最上位候補の reason に特定の語が含まれるかで合否を決める。
        if r.get("expect_reason_contains") is not None or r.get("expect_reason_not_contains") is not None:
            top_reason = str(detail[0][2]) if detail else ""
            want = r.get("expect_reason_contains")
            ng = r.get("expect_reason_not_contains")
            ok = True
            if want is not None and want not in top_reason:
                ok = False
            if ng is not None and ng in top_reason:
                ok = False
            if ok:
                res, npass = "PASS", npass + 1
            else:
                res, nfail = "**FAIL**", nfail + 1
        elif r.get("expect_not") is not None:
            if got == r["expect_not"]:
                res, nfail = "**FAIL**", nfail + 1
            else:
                res, npass = "PASS", npass + 1
        elif r.get("expect") is None:
            res, nskip = "—", nskip + 1
        elif got == r["expect"]:
            res, npass = "PASS", npass + 1
        else:
            res, nfail = "**FAIL**", nfail + 1
        rows.append((r, got, res, detail))

    if a.md:
        print(f"### 意思決定テスト要件 — `{a.agent}`\n")
        print(f"要件 **{len(reqs)}件** / PASS {npass} / FAIL {nfail} / "
              f"期待値未定義 {nskip} / 重複 {len(dups)}\n")
        print("| ID | 分類 | 状況 | 期待する手 | 実際 | 結果 | 根拠 |")
        print("|---|---|---|---|---|---|---|")
        for r, got, res, _ in rows:
            _e = ("NOT " + nm(r['expect_not'])) if r.get('expect_not') is not None else nm(r.get('expect'))
            print(f"| {r['id']} | {r['cat']} | {r['situation']} | {_e} "
                  f"| {nm(got)} | {res} | {r['rationale']} |")
        # ★決定論的な実動作ログ(なぜその手を選んだか)を必ず残す
        print("\n#### 実動作ログ(各候補のスコアと理由)\n")
        for r, got, res, detail in rows:
            print(f"**[{r['id']}]** {r['situation']} → 選択 `{nm(got)}` ({res})\n")
            print("| 候補 | score | reason |")
            print("|---|---|---|")
            for c, sc, reason in detail:
                mark = " ←選択" if c == got else ""
                print(f"| {nm(c)}{mark} | {sc} | {reason} |")
            print()
    else:
        print(f"agent: {a.agent}")
        print(f"要件 {len(reqs)}件: PASS {npass} / FAIL {nfail} / 未定義 {nskip} / "
              f"重複 {len(dups)}\n")
        for r, got, res, detail in rows:
            print(f"  [{r['id']}] {r['cat']}: {r['situation']}")
            _e = ("NOT " + nm(r['expect_not'])) if r.get('expect_not') is not None else nm(r.get('expect'))
            print(f"        期待={_e}  実際={nm(got)}  -> {res}")
            if a.verbose or res == "**FAIL**":
                for c, sc, reason in detail:
                    mark = " ←" if c == got else "  "
                    print(f"        {mark} {nm(c):14s} {sc:>7} {reason[:64]}")
        if dups:
            print("\n★重複した要件(判定変数が同一):")
            for d, orig in dups:
                print(f"  {d} は {orig} と等価")
    return 1 if (nfail or dups) else 0


if __name__ == "__main__":
    sys.exit(main())
