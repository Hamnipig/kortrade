"""최종 수요 축 검증 — '현지화'와 '점유율 상실'을 가르는가. (API 호출 없음)

실행:  python tests/test_demand.py

이 레이어의 존재 이유 한 줄:
**(b)현지화와 (c)점유율 상실은 한국 수출을 똑같이 줄이지만 투자 판단이 정반대다.**
한국 수출 데이터만으로는 (c)를 원리적으로 볼 수 없다 — 미국 시장이 두 배가 됐는지
반토막 났는지 알 방법이 자체에 없기 때문이다.
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from kortrade import battery as B  # noqa: E402
from kortrade import demand as D  # noqa: E402
from kortrade.store import Store  # noqa: E402


def test_config():
    c = D.load()
    assert c.validate() == [], c.validate()
    codes = {x.code: x for x in c.codes}
    # 미국 HTS 통계품목 — 한국 HSK 에 없는 **시스템 단위** 분류가 이 축의 핵심이다
    assert "8507600030" in codes, "컨테이너형 BESS 코드가 빠졌다"
    assert "8507600010" in codes and "8507600090" in codes
    # ★ USITC 원문을 직접 확인하지 못했다(JS 렌더). 기계가 확인하기 전에는 열지 않는다.
    assert all(x.status == "draft" for x in c.codes), \
        "미검증 HTS 코드가 active 로 올라갔다 — run_demand.py 의 설명 대조를 거쳐야 한다"
    assert all(x.expect for x in c.codes), "설명 대조 문자열이 없으면 자동 검증이 불가능하다"
    assert c.partner == "5800", "Census 한국 CTY_CODE"
    print(f"  ✓ 설정 — HTS {len(c.codes)}개(전부 draft) · 한국 CTY {c.partner}")


def test_attribution_separates_onshoring_from_share_loss():
    """이 레이어 전체가 이 한 가지를 위해 있다."""
    # ★ 2026-09-29 정정 — 비중 하락 하나로 '경쟁 패배'라고 말하면 **안 된다.**
    #   미국 수입의 한국 비중은 **선적 원산지 비중**이지 기업 점유율이 아니다.
    #   LG엔솔·삼성SDI가 미시간·조지아에서 만들어 팔면 그 물량은 미국 수입에
    #   아예 안 잡힌다 — 즉 현지화가 진행될수록 한국 비중은 반드시 떨어진다.
    #   같은 그림이 (a)경쟁 패배 (b)현지화 (c)제3국 기지 재배치 에서 모두 나온다.
    #   그래서 **현지화지수를 두 번째 조건으로** 요구한다.

    # 현지화지수를 모르면 → 원인 미상. 우기지 않는다.
    v = D.attribute(kr_yoy=-13.0, imp_yoy=25.0, share_now=18.0, share_prev=30.0,
                    cap_yoy=40.0)
    assert v["code"] == "share_down_unknown", v
    assert v["shareChg"] == -12.0, v
    assert "구분할 수 없습니다" in v["note"]

    # 현지화지수가 함께 올랐으면 → **현지화**. 부품·소재는 계속 나간다는 뜻이다.
    v = D.attribute(-13.0, 25.0, 18.0, 30.0, 40.0, loc_now=1.6, loc_prev=0.7)
    assert v["code"] == "localizing", v
    assert "경쟁 패배가 아니라" in v["note"]

    # 현지화지수가 그대로인데 비중만 빠졌으면 → 그때 비로소 **점유율 상실 의심**
    v = D.attribute(-13.0, 25.0, 18.0, 30.0, 40.0, loc_now=0.72, loc_prev=0.70)
    assert v["code"] == "share_loss", v
    assert "폴란드·헝가리" in v["note"], "제3국 기지 가능성 경고가 빠졌다"

    # 설치는 느는데(+40%) 수입은 줄고(−20%) 비중은 유지 → **현지 생산 대체**
    v = D.attribute(-13.0, -20.0, 30.0, 31.0, 40.0)
    assert v["code"] == "onshoring", v

    # 설치도 수입도 함께 감소 → **수요 위축**
    v = D.attribute(-13.0, -20.0, 30.0, 31.0, -15.0)
    assert v["code"] == "demand_down", v

    # 시장도 크고 우리 몫도 지킴
    assert D.attribute(20.0, 25.0, 31.0, 30.0, 30.0)["code"] == "expanding"
    assert D.attribute(20.0, 25.0, 36.0, 30.0, 30.0)["code"] == "share_gain"

    # ★ 한 축만 들어와도 말할 수 있는 데까지는 말한다.
    #   Census 키는 2026-05-12 부터 필수가 됐고 발급 메일이 늦는 일이 있어서,
    #   EIA 키만 먼저 들어오는 상황이 실제로 생긴다.
    # ★ 데이터는 있는데 **전년 동기가 없는** 경우를 '축 없음'이라 말하면 안 된다.
    #   실측: 미국 수입 $9,846M 이 화면에 찍혀 있는데 판정이 "미국 축 없음"이었다.
    lvl = D.attribute(-13.0, None, 6.9, None, None)
    assert lvl["code"] == "level_only", lvl
    assert "6.9%" in lvl["note"] and "전년 동기 데이터가 없어" in lvl["note"]

    only_eia = D.attribute(-13.0, None, None, None, 35.0)
    assert only_eia["code"] == "demand_ok_partial", only_eia
    assert "수요 위축은 아닙니다" in only_eia["note"]
    assert "구분할 수 없습니다" in only_eia["note"], "구분 불가를 숨기면 안 된다"
    assert D.attribute(-13.0, None, None, None, -15.0)["code"] == "demand_down"
    # Census 만 있어도 비중 변화는 잡힌다 — 다만 현지화지수 없이는 원인을 못 정한다
    assert D.attribute(-13.0, 25.0, 18.0, 30.0, None)["code"] == "share_down_unknown"
    assert D.attribute(-13.0, 25.0, 18.0, 30.0, None,
                       loc_now=0.72, loc_prev=0.70)["code"] == "share_loss"

    # ★ 미국 축이 없으면 **솔직하게 판정 불가**를 내려야 한다. 우기면 안 된다.
    p = D.attribute(-13.0, None, None, None, None)
    assert p["code"] == "partial", p
    assert "구분할 수 없" in p["note"]
    assert D.attribute(None, 10.0, 20.0, 20.0, 10.0)["code"] == "unknown"

    # 보합 구간 — 부호만 보면 매달 결론이 뒤집힌다
    assert D.attribute(-13.0, 2.0, 30.0, 31.0, 1.0)["code"] not in ("share_loss",)
    print("  ✓ 판정 — 현지화 / 점유율 상실 / 수요 위축 분리, 축 없으면 판정 불가")


def test_share_and_index_guards():
    assert D.share(30e6, 100e6) == 30.0
    assert D.share(3e6, 10e6) is None, "기저가 작으면 비중을 내지 않는다"
    assert D.share(None, 100e6) is None
    # 지수는 **비교용**이다. 단위가 다른 계열을 한 축에 올리기 위한 것.
    # 기준월은 **첫 유효값**(0 이 아닌)이다. 0 으로 나누면 계열이 통째로 사라진다.
    # ★ 0 은 0.0 이 아니라 **None** 이어야 한다. 0 으로 찍으면 선이 바닥에 깔려
    #   "그 달 수입이 0이었다"로 읽히는데, 실제로는 대개 "그 품목이 아직 없었다"다.
    assert D.index([None, 0, 50.0, 75.0]) == [None, None, 100.0, 150.0]
    assert D.index([None, 0, 0]) is None

    # ── 공통 기준월 (2026-09-28 실측 사고) ──────────────────────────────
    # 계열마다 제 첫 값을 100으로 잡으면 시작점이 다른 계열끼리 비교가 무의미해진다.
    # 실제로 한국 수출은 2024-03부터, 미국 BESS 수입은 2026-01부터였는데(통계품목
    # 신설 추정) 각자 100에서 출발시키니 화면에서 "미국 수입 폭증"으로 보였다.
    kr = [100.0] * 30
    imp = [0] * 24 + [50.0, 60.0, 70.0, 80.0, 90.0, 100.0]
    r = D.common_index({"kr": kr, "imp": imp})
    assert r["base"] == 24, r["base"]                  # 둘 다 값이 있는 첫 달
    assert r["idx"]["kr"][24] == 100.0 and r["idx"]["imp"][24] == 100.0
    assert r["idx"]["imp"][25] == 120.0                # 50 -> 60
    assert r["idx"]["imp"][:24] == [None] * 24, "없던 구간이 0 으로 깔리면 안 된다"
    assert r["starts"] == {"kr": 0, "imp": 24}
    # 겹치는 구간이 없으면 **지수를 만들지 않는다** — 틀린 그림보다 '비교 불가'가 낫다
    none_overlap = D.common_index({"a": [1, 2, 0, 0], "b": [0, 0, 3, 4]})
    assert none_overlap["base"] is None and none_overlap["idx"] is None
    assert "겹치지 않아" in none_overlap["note"]
    assert D.common_index({})["idx"] is None
    print("  ✓ 가드 — 작은 기저 / 0 기준월")


def _rd():
    """scripts/run_demand.py 를 모듈로 올린다 (수집기를 가짜 응답으로 돌리기 위해)."""
    spec = importlib.util.spec_from_file_location(
        "rd_test", ROOT / "scripts" / "run_demand.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def _bb():
    spec = importlib.util.spec_from_file_location("bb", ROOT / "scripts" / "build_battery.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def test_build_attaches_demand():
    """빌드 산출물에 최종 수요 축이 실리고, 판정이 실제로 갈리는지."""
    import test_battery as T
    bb, cfg = _bb(), B.load()
    td = Path(tempfile.mkdtemp())
    db = td / "d.sqlite"
    months = T._fixture(db)

    # 미국 수입: 전세계는 커지는데(+60%) 한국분은 줄어든다 → 점유율 상실이어야 한다
    rows = []
    n = len(months)
    for i, p in enumerate(months):
        grow = 1 + 0.03 * i
        rows.append({"source": "census", "series": "8507600030:ALL", "period": p,
                     "value": 400e6 * grow, "unit": "USD"})
        rows.append({"source": "census", "series": "8507600030:KR", "period": p,
                     "value": 160e6 * max(0.2, 1 - 0.025 * i), "unit": "USD"})
        rows.append({"source": "eia", "series": "capacity", "period": p,
                     "value": 20000 * grow, "unit": "MW"})
    with Store(db) as st:
        st.upsert_demand(rows)
        payload = bb.build(st, cfg)

    assert payload, "배터리 payload 없음"
    dm = payload.get("demand")
    assert dm and dm["ok"], dm
    assert dm["months"] == payload["months"], "차트 축이 배터리 본체와 어긋난다"
    assert dm["picked"] == "8507600030", dm["picked"]
    assert dm["imp"]["yoy"] and dm["imp"]["yoy"] > 20, dm["imp"]
    assert dm["imp"]["share"] is not None and dm["imp"]["sharePrev"] is not None
    assert dm["imp"]["share"] < dm["imp"]["sharePrev"], "점유율이 떨어져야 하는 시드다"
    # 이 픽스처는 상류(부품·소재)가 계속 늘어나므로 현지화지수가 오른다 →
    # 비중이 빠져도 '점유율 상실'이 아니라 **현지화**로 판정돼야 맞다.
    assert dm["verdict"]["code"] == "localizing", dm["verdict"]
    assert dm["loc"]["now"] is not None, "대미 현지화지수가 판정에 안 들어갔다"
    # 원산지 분해가 붙어야 "그 자리를 누가 가져갔나"를 볼 수 있다
    assert "origins" in dm, "원산지 분해가 없다"
    # 지수는 세 축 모두 100 에서 출발해야 한다 (합산이 아니라 비교라는 표시)
    for k in ("kr", "imp", "cap"):
        ser = dm["idx"].get(k)
        if ser:
            assert next(v for v in ser if v is not None) == 100.0, (k, ser[:3])
    # 갱신주기가 다르다는 사실이 페이로드에 남아 있어야 한다
    assert len(dm["sources"]) == 3 and all(x["freq"] for x in dm["sources"])
    # ★ 비교창 안에서 실제 관측된 개월수 — 신설 품목은 8개월 창에 6개월치뿐인데
    #   머리글이 "최근 8개월"이면 8개월 합계로 읽힌다 (2026-09-29 실측).
    assert dm["kr"]["n"] and dm["imp"]["n"], (dm["kr"].get("n"), dm["imp"].get("n"))
    # ★ 설치용량은 스톡이라 합계가 아니라 최신 관측 시점 값이고, 그 시점을 밝혀야 한다
    assert "asOf" in dm["cap"], "설치용량의 기준 시점이 없다"
    print(f"  ✓ 빌드 — 미국 수입 +{dm['imp']['yoy']}% · 한국 점유율 "
          f"{dm['imp']['sharePrev']}% → {dm['imp']['share']}% "
          f"[{dm['verdict']['label']}]")


def test_build_without_demand_data_is_graceful():
    """키가 없으면 이 축만 비고 나머지는 그대로 돌아야 한다."""
    import test_battery as T
    bb, cfg = _bb(), B.load()
    db = Path(tempfile.mkdtemp()) / "e.sqlite"
    T._fixture(db)
    with Store(db) as st:
        payload = bb.build(st, cfg)
    assert payload and payload["stages"], "수요 축이 없다고 배터리 빌드가 죽으면 안 된다"
    assert payload["demand"]["ok"] is False
    assert payload["demand"]["note"], "왜 비었는지 화면에 말할 근거가 없다"
    assert payload["demand"]["verdict"]["code"] in ("partial", "unknown")
    # ★ 원인을 뭉뚱그리면 안 된다. 실제로 원인이 **워크플로 단계 순서**였는데
    #   "키를 못 찾았거나 아직 실행되지 않았습니다" 로만 떠서 화면만 보고는
    #   알 수 없었다 (2026-09-28). 축별 상태를 따로 낸다.
    ax = payload["demand"]["axes"]
    assert set(ax) == {"census", "eia"} and all(v["note"] for v in ax.values()), ax
    assert ax["census"]["ok"] is False and ax["eia"]["ok"] is False
    print("  ✓ 키 없음 — 이 축만 비고 파이프라인은 계속 돈다 (원인·축별 상태 표시)")


def test_collection_runs_before_build():
    """★ 수집이 빌드보다 **앞**에 있어야 한다.

    2026-09-28 실측 버그: `수집 — 최종 수요` 단계가 `사이트 데이터 생성` **뒤**에
    있었다. build_battery.py 는 DB 의 demand_series 와 data/demand_verify.json 을
    읽으므로, 순서가 뒤집히면 **키를 넣어도 패널이 영원히 빈다.** 그리고 화면에는
    "키를 못 찾았거나 아직 실행되지 않았습니다" 로만 떠서 원인을 알 수 없다.
    """
    import yaml
    d = yaml.safe_load((ROOT / ".github" / "workflows" / "update.yml").read_text(encoding="utf-8"))
    names = [s.get("name", "") for s in d["jobs"]["collect"]["steps"]]
    i_dem = next(i for i, n in enumerate(names) if "최종 수요" in n)
    i_bld = names.index("사이트 데이터 생성")
    assert i_dem < i_bld, (
        f"최종 수요 수집({i_dem + 1})이 사이트 빌드({i_bld + 1})보다 뒤에 있다 — "
        "키가 있어도 패널이 영원히 빈다")
    # 다른 수집 단계들도 같은 함정에 빠지지 않았는지 함께 본다
    for kw in ("섹터 국가별", "워치리스트", "유니버스", "속보"):
        i = next((i for i, n in enumerate(names) if kw in n), None)
        assert i is None or i < i_bld, f"'{kw}' 수집이 빌드 뒤에 있다"
    print(f"  ✓ 단계 순서 — 수집({i_dem + 1}) < 빌드({i_bld + 1})")


def test_collector_never_leaks_key_and_exits_clean():
    src = (ROOT / "scripts" / "run_demand.py").read_text(encoding="utf-8")
    # ★ URL 에 키가 들어간다. 로그에 URL 을 통째로 찍으면 공개 레포에 키가 남는다.
    assert 'url.split("?")[0]' in src, "요청 실패 로그가 URL 전체를 찍는다 — 키가 샌다"
    assert "print(url" not in src and "log.info(url" not in src
    assert 'os.environ.get("CENSUS_API_KEY"' in src and 'os.environ.get("EIA_API_KEY"' in src
    # 키가 없을 때 **0 으로 끝나야** 워크플로가 죽지 않는다
    assert "return 0" in src.split("없어 최종 수요 축을 건너뜁니다")[1][:500]
    # 연료코드를 추측해 박지 않고 API 에게 묻는다
    assert "def discover_eia" in src and "facet/" in src
    # EIA v2 는 숫자를 문자열로 준다 — float() 없이 더하면 문자열 연결이 된다
    assert "float(r.get(col))" in src
    # ★ 페이지네이션 — 이 라우트는 **발전기 단위**라 미국 배터리 설비만 월 수천 행이고
    #   EIA 는 요청당 5,000행이 상한이다. 한 번만 부르면 앞쪽 몇 달치만 받고
    #   최근월을 통째로 날린다 → YoY 가 안 나오고 화면은 '데이터 없음'이 된다.
    assert "offset" in src and "MAX_PAGES" in src and "PAGE = 5000" in src, \
        "EIA 응답 페이지네이션이 없다 — 최근월이 잘린다"
    assert 'resp.get("total")' in src, "받은 행 수를 총량과 대조하지 않는다"
    # ★ status 는 코드('OP')로도 설명('Operating')으로도 온다. 설명만 보고 거르면
    #   코드로 오는 응답에서 전부 걸러져 0행이 된다.
    assert 'st.upper() in [x.upper() for x in cfg.status_filter]' in src and \
           '"operat" in st.lower()' in src, "status 코드/설명 양쪽을 받지 않는다"
    # ★ Census time 파라미터 — "from+X+to+Y" 를 그대로 넣으면 requests 가 '+' 를
    #   %2B(리터럴 플러스)로 인코딩해 Census 가 못 읽는다. **공백**이어야 한다.
    assert 'f"from {start} to {end}"' in src, \
        "time 파라미터에 '+' 를 직접 넣고 있다 — %2B 로 인코딩돼 행이 0개가 된다"
    # 주석은 사고 경위를 설명하느라 'from+' 를 언급한다 — **실행되는 줄**만 본다
    _cen = src.split("def collect_census")[1].split("\ndef ")[0]
    _code = "\n".join(l for l in _cen.splitlines() if not l.lstrip().startswith("#"))
    assert "from+" not in _code, "Census 쿼리에 리터럴 '+' 가 남아 있다"
    # ★ 'batter' 하나로는 EIA 배터리 축을 못 찾는다.
    #   energy_source_code 의 MWH 설명은 "Electricity used for energy storage" 다.
    cfg = D.load()
    assert "storage" in cfg.match_any, "'storage' 가 없으면 energy_source_code 를 놓친다"
    assert "MWH" in cfg.match_codes, "배터리 에너지원 코드 MWH 를 코드로도 봐야 한다"
    assert cfg.facet_candidates[0] == "technology", \
        "technology 가 'Batteries' 로 잡히는 유일한 축이라 맨 앞이어야 한다"
    # 2026-09-29 실호출로 확정된 라우트. 되돌아가면 안 된다.
    assert cfg.routes[0] == "electricity/operating-generator-capacity", cfg.routes[0]
    ycfg = (ROOT / "config" / "demand.yaml").read_text(encoding="utf-8")
    assert "Inventory of Operable Generators" in ycfg, \
        "확정된 EIA 메타데이터 근거가 설정에 안 남아 있다"
    assert "가동 가능 발전기 인벤토리" in ycfg, \
        "계획 설비가 섞인다는 경고가 없으면 나중에 status 필터를 지우게 된다"
    # ★ 실패했을 때 무엇을 봤는지 남겨야 다음 실행이 깜깜하지 않다
    assert "diag" in src and "samples" in src, "탐색 실패 시 진단을 안 남긴다"
    # ★ EIA facet 값 엔드포인트는 **끝에 슬래시**가 있어야 한다 (문서 예시:
    #   .../facet/sectorid/?api_key=...). 없으면 404 → "배터리 축 못 찾음"으로 보이는데
    #   실제로는 부르지도 못한 것이다. 2026-09-29 실측으로 확인된 실패 원인.
    assert '/facet/{fid}/"' in src, "facet URL 끝에 슬래시가 없다 — 404 로 떨어진다"
    # ★ 이 표는 '운전 중'이 아니라 가동 가능 발전기 **인벤토리**다. 계획·폐지가 섞여 있고
    #   발전기 x 월 단위라 행이 폭증한다. 12페이지(6만)로는 최근월이 잘린다.
    assert "MAX_PAGES = 45" in src, "페이지 상한이 낮으면 최근월이 잘린다"
    assert 'facets[status]' in src, "계획 설비를 서버에서 거르지 않는다"
    # status 코드를 잘못 짚어 0행이 되는 경우를 스스로 되돌린다
    assert "statusRetry" in src and "필터 없이 받았습니다" in src, \
        "status 필터로 0행이 됐을 때 되돌리지 않는다"
    assert "LAST" in src and '"status": r.status_code' in src, \
        "상태코드를 안 남기면 '행 없음'과 '파라미터 오류'를 구분할 수 없다"
    print("  ✓ 수집기 — 키 미노출 · 키 없으면 정상 종료 · 코드 자동 발견")


def test_ma3_propagates_null():
    """이동평균이 null 을 0 으로 바꾸면 '데이터 없음'이 '값이 0'으로 그려진다.

    2026-09-29 실측 사고
        미국 수입 계열은 2026-02 부터인데, 그 앞 구간이 화면에서 **바닥에 붙은
        평평한 선**으로 나왔다. JS 에서 `null + null + null === 0` 이라
        ma3 가 없는 구간을 0 으로 만들어 버렸기 때문이다.
        index() 에서 0 을 None 으로 바꿔 둔 수정이 여기서 통째로 무력화됐다.
        경계에서도 (null+null+v)/3 = v/3 이라 3개월에 걸쳐 가짜로 차오른다.
    """
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    i = html.index("const ma3 =")
    body = html[i:i + 400]
    assert "w.some(v => v == null)" in body, "ma3 가 null 을 전파하지 않는다"
    assert "a[i]+a[i-1]+a[i-2]" not in body, "옛 ma3(널을 0으로 만드는 식)가 남아 있다"

    # 지수 차트는 이동평균을 걸지 않아야 기준월이 정확히 100 으로 찍힌다
    blk = html[html.index("function renderDemand"):]
    blk = blk[:blk.index("/* 이 탭의 첫 화면")]
    assert "ma3(idx.idx[k])" not in blk, \
        "지수 차트에 이동평균이 걸려 기준월이 100 으로 안 찍힌다"
    print("  ✓ 이동평균 null 전파 · 지수 차트는 평활 없음")


def test_wired_into_site_and_workflow():
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    # 공통 기준월과 계열 시작 시점이 화면에 나와야 한다
    for t in ("공통 기준월", "계열별 관측 시작", "통계품목 신설", "비어 있는 축"):
        assert t in html, f"화면에 {t} 안내가 없다"
    for t in ("renderDemand", 'id="bdem"', "DVCLS", "최종 수요 대조"):
        assert t in html, f"화면에 {t} 가 없다"
    # 합산 금지 경고는 이 패널의 핵심이다 — 지우면 안 된다
    assert "세 축을 더하지 마십시오" in html
    assert "GWh 로 환산하지 않습니다" in html
    assert "수요이지 한국의 공급이 아닙니다" in html
    # ★ 틀린 주장이 되살아나면 안 된다 (2026-09-29 정정)
    assert "현지화가 아니라 경쟁 패배입니다" not in html, \
        "비중 하락을 곧 경쟁 패배로 단정하는 문구가 되살아났다"
    for t in ("선적 원산지 비중", "미국 BESS 수입 원산지", "대미 현지화지수",
              "미국 현지 생산분은 여기 어디에도 안 잡힙니다"):
        assert t in html, f"화면에 '{t}' 안내가 없다"
    assert "CENSUS_API_KEY" in html and "EIA_API_KEY" in html, \
        "키가 없을 때 무엇을 하면 되는지 안내가 없다"
    wf = (ROOT / ".github" / "workflows" / "update.yml").read_text(encoding="utf-8")
    assert "run_demand.py" in wf, "자동 갱신에 최종 수요 수집이 빠졌다"
    assert "continue-on-error: true" in wf
    assert "3028661a" not in wf
    print("  ✓ 화면·자동화 연결 (합산 금지 경고 포함)")


def test_aggregate_country_groupings_never_enter_the_world_total():
    """★ 2026-10-02 실측 버그. 이 축에서 가장 큰 숫자 오류였다.

    실제로 저장돼 있던 원산지 상위 목록(site/data/battery.json):
        APEC         $2,446.2M (24.8%)
        PACIFIC RIM  $2,144.1M (21.8%)
        OECD         $1,664.9M (16.9%)
        ASEAN          $440.1M  (4.5%)
        NATO           $227.9M  (2.3%)
    이들은 **나라가 아니라 집계그룹**이다. 그런데 코드가 0026·0014·0022·0027·
    0023 으로 전부 4자리 숫자라서 "4자리 숫자만 센다" 필터를 그대로 통과했다.
    결과: 전세계 합계(:ALL)에 같은 물건이 여러 번 더해져 분모가 부풀고,
    **한국 비중이 그만큼 가짜로 낮게** 찍혔다. 그 비중을 받아 attribute() 가
    'share_loss(점유율 상실)' 쪽으로 기울었다 — 숫자 하나가 판정을 뒤집는 자리다.

    방어는 두 겹이다. 서버에서 거르고(SUMMARY_LVL=DET), 응답에서도 거른다
    (0으로 시작하는 코드 제외). 파라미터가 무시돼도 합계가 깨지지 않게 한다.
    """
    src = (ROOT / "scripts" / "run_demand.py").read_text(encoding="utf-8")
    assert '"SUMMARY_LVL": "DET"' in src, \
        "집계그룹을 서버에서 거르지 않는다 — variables.json: " \
        "\"Detail ('DET') or Country Grouping ('CGP') indicator\""
    assert 'cc.startswith("0")' in src, \
        "응답 쪽 2차 방어가 없다 — 집계그룹 코드는 전부 0 으로 시작한다"
    # 실행되는 줄에서 확인한다 (주석에만 있으면 방어가 아니다)
    cen = src.split("def collect_census")[1].split("\ndef ")[0]
    code = "\n".join(l for l in cen.splitlines() if not l.lstrip().startswith("#"))
    assert "SUMMARY_LVL" in code and 'cc.startswith("0")' in code, \
        "방어가 주석에만 있다"
    # 집계그룹이 기지 목록으로 들어오는 것도 막혀야 한다
    cfg = D.load()
    assert not D.is_base(cfg, "0027", "ASEAN"), "집계그룹이 '기지'로 인정됐다"
    assert not D.is_base(cfg, "0026", "APEC")
    # ★ UPSERT 는 덮어쓰기만 한다 — 이미 저장된 집계그룹 계열(…:C:0026)은
    #   수집 필터를 고쳐도 DB 에 남아 원산지 표에 계속 찍힌다. 지워야 사라진다.
    assert 'purge_demand("census"' in src, \
        "옛 실행이 남긴 집계그룹 계열을 지우지 않는다 — 화면에 APEC 이 계속 남는다"
    st_src = (ROOT / "kortrade" / "store.py").read_text(encoding="utf-8")
    assert "def purge_demand" in st_src and "DELETE FROM demand_series" in st_src
    # 빌드 쪽에도 마지막 방어가 있어야 한다 (DB 에 남아 있어도 화면에 안 올린다)
    bsrc = (ROOT / "scripts" / "build_battery.py").read_text(encoding="utf-8")
    bcode = "\n".join(l for l in bsrc.splitlines() if not l.lstrip().startswith("#"))
    assert 'cc.startswith("0")' in bcode, "빌드 쪽 집계그룹 방어가 없다"
    print("  ✓ 집계그룹 차단 — DET + 응답 필터 + 빌드 필터 (3중) · 옛 계열 삭제")


def test_overseas_bases_are_separated_from_competitors():
    """한국 기업의 해외 기지發을 '경쟁사'로 세면 멀쩡한 기업이 훼손으로 읽힌다.

    말레이시아가 이 축에 들어온 이유:
      국내 ESS·원통형 부품사가 말레이시아에 생산을 이원화해 뒀고, 그 기지의
      생산물은 **현지에서 북미로 직송**된다. 즉 한국 통관 수출에서 사라진다.
      한국發 비중만 보면 "하락"이지만 물건은 사라지지 않았다.
    """
    cfg = D.load()
    assert cfg.bases, "한국 기업 해외기지 목록(kr_bases)이 없다"
    labels = {b.label for b in cfg.bases}
    assert "말레이시아" in labels, "말레이시아가 기지 목록에 없다"
    # ★ 매칭은 코드가 아니라 이름으로 — 손으로 적은 코드 오타가 다른 나라를 센다
    assert D.is_base(cfg, "5570", "MALAYSIA"), "이름 매칭이 안 된다"
    assert D.is_base(cfg, "9999", "MALAYSIA"), \
        "코드가 달라도 이름이 맞으면 기지다 (코드는 참고값이어야 한다)"
    # 중국은 절대 기지가 아니다 — 중국發 대미 수입의 대부분은 중국 기업 물량이고,
    # 넣으면 '한국기업 귀속 상한'이 무의미해진다
    assert not D.is_base(cfg, "5700", "CHINA"), \
        "중국을 기지로 넣으면 귀속 상한이 의미를 잃는다"
    # 한국을 기지로 넣으면 두 번 더해진다 — 설정 검증이 잡아야 한다
    bad = D.DemandConfig(codes=[D.ImportCode("8507600030", "x", "draft", "y")],
                         bases=[D.Base(match="KOREA", label="한국")],
                         cap_enabled=False)
    assert any("두 번" in e for e in bad.validate()), bad.validate()
    print(f"  ✓ 기지 {len(cfg.bases)}개 — 이름 매칭 · 중국/한국 배제")


def test_base_shift_is_not_called_share_loss():
    """한국發 비중이 빠졌을 때, 기지 포함 비중이 지켜지면 **기지 이전**이다.

    이게 이 변경의 핵심이다. 같은 '비중 하락' 그림에서
        기지 포함해도 하락 → 점유율 상실 (구조적 훼손)
        기지 포함하면 유지 → 기지 이전   (실적은 멀쩡할 수 있다)
    두 판정은 투자 결론이 정반대다. 한 줄만 보면 영원히 구분할 수 없다.
    """
    # 시장 +20%, 한국發 비중 16%→10% (−6%p)
    shift = D.attribute(-13, 20, 10.0, 16.0, 5.0, wide_now=18.0, wide_prev=19.0)
    assert shift["code"] == "base_shift", shift
    assert shift["wideChg"] == -1.0, shift
    assert "상한" in shift["note"], "상한이라는 경고가 판정문에서 빠졌다"

    lost = D.attribute(-13, 20, 10.0, 16.0, 5.0, wide_now=12.0, wide_prev=19.0)
    assert lost["code"] == "share_loss", lost

    # 기지 축이 없으면 예전 경로(현지화지수)로 떨어져야 한다 — 단정하지 않는다
    none_ = D.attribute(-13, 20, 10.0, 16.0, 5.0)
    assert none_["code"] == "share_down_unknown", none_
    print(f"  ✓ 기지 이전 ≠ 점유율 상실 — [{shift['label']}] vs [{lost['label']}]")


def test_supply_market_is_judged_by_utilization_not_localization():
    """공급기지는 현지화지수로 판정하면 안 된다 — 완제품 분모가 0 에 가깝다.

    말레이시아는 수요처가 아니라 삼성SDI 의 **공장이 있는 곳**이다. 거기로 가는
    완제품(ESS 셀) 수출은 거의 없고, 한국發 **부품·소재가 곧 그 공장의 가동률**,
    **장비가 증설**이다. 같은 숫자를 (부품+소재)/완제품 으로 나누면 분모가 0 에
    가까워 지수가 폭발하고 '현지화 완료'라는 가짜 판정이 나온다.
    """
    bt = B.load()
    assert "MY" in bt.markets, "말레이시아 국가 분해를 수집하지 않는다"
    assert "MY" in bt.supply_markets, "말레이시아가 공급기지로 분류돼 있지 않다"
    assert bt.validate() == [], bt.validate()
    # 수집하지 않는 나라를 공급기지로 적는 사고를 설정 검증이 잡아야 한다
    import copy
    bad = copy.copy(bt); bad.supply_markets = ["ZZ"]
    assert any("ZZ" in e for e in bad.validate()), bad.validate()
    # 판정: 소재↑ 장비↑ = 가동 확대 + 증설 / 소재↓ 장비↑ = 증설 선행
    assert B.supply_verdict(22, 40)["code"] == "ramp"
    assert B.supply_verdict(22, 0)["code"] == "running"
    assert B.supply_verdict(-20, 40)["code"] == "preparing"
    assert B.supply_verdict(-20, -10)["code"] == "slowing"
    assert B.supply_verdict(None, 40)["code"] == "unknown", \
        "상류 전년치가 없으면 가동률을 말할 수 없다"
    print("  ✓ 공급기지 — 상류=가동률 / 장비=증설 (현지화지수 미적용)")


def test_malaysia_cylindrical_caveat_is_on_screen():
    """★ 말레이시아 기지는 **원통형**이다. ESS 컨테이너가 아니다.

    삼성SDI 는 2022-07 세렘반 2공장 착공 때 원통형 라인에 1.7조원을 투자한다고
    밝혔다. 따라서 말레이시아發 8507.60 물량은 8507600090(기타: 셀·모듈) 쪽에
    떨어지고 8507600030(외함 수납 ESS 시스템)에는 거의 안 나타난다.
    이 기지를 'ESS 귀속'으로 읽으면 틀린다 — 그 경고가 화면에 있어야 한다.
    """
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    assert "원통형" in html, "말레이시아 기지의 품목 성격 경고가 화면에 없다"
    assert "8507600090" in html, "원통형이 어느 코드로 떨어지는지 안 밝힌다"
    for t in ("한국 기업 해외 생산기지發", "한국기업 기지", "공급기지",
              "선적지 이동", "상한"):
        assert t in html, f"화면에 '{t}' 가 없다"
    # B/L 로는 금액 트래킹이 안 된다는 사실을 화면에 남긴다 (다시 제안되지 않게)
    assert "CBP 가 삭제" in html, \
        "미국 B/L 의 HS 코드가 벤더 추정값이라는 한계가 화면에 없다"
    ycfg = (ROOT / "config" / "demand.yaml").read_text(encoding="utf-8")
    assert "세렘반" in ycfg and "원통형" in ycfg, "설정에 기지 성격 근거가 없다"
    assert "countryname.html" in ycfg, "Schedule C 코드 출처가 설정에 없다"
    bcfg = (ROOT / "config" / "battery.yaml").read_text(encoding="utf-8")
    assert "supply_markets" in bcfg and "가동률" in bcfg
    print("  ✓ 원통형 경고 · 상한 표시 · B/L 한계가 화면·설정에 남아 있다")


def test_build_attaches_overseas_bases():
    """빌드 산출물에 기지 축이 실리고, 상한 경고가 따라붙는지."""
    import test_battery as T
    bb, cfg = _bb(), B.load()
    db = Path(tempfile.mkdtemp()) / "f.sqlite"
    months = T._fixture(db)
    rows = []
    for i, p in enumerate(months):
        grow = 1 + 0.03 * i
        rows.append({"source": "census", "series": "8507600030:ALL", "period": p,
                     "value": 400e6 * grow, "unit": "USD"})
        # 한국發은 줄고, 말레이시아發이 그만큼 늘어나는 시드 — '기지 이전'이 정답
        rows.append({"source": "census", "series": "8507600030:KR", "period": p,
                     "value": 160e6 * max(0.2, 1 - 0.03 * i), "unit": "USD"})
        rows.append({"source": "census", "series": "8507600030:C:5800", "period": p,
                     "value": 160e6 * max(0.2, 1 - 0.03 * i), "unit": "USD"})
        rows.append({"source": "census", "series": "8507600030:C:5570", "period": p,
                     "value": 30e6 * (1 + 0.09 * i), "unit": "USD"})
        rows.append({"source": "census", "series": "8507600030:C:5700", "period": p,
                     "value": 90e6 * grow, "unit": "USD"})
    with Store(db) as st:
        st.upsert_demand(rows)
        st.save_json("demand_verify", {}) if hasattr(st, "save_json") else None
        payload = bb.build(st, cfg)
    dm = payload["demand"]
    bs = dm["bases"]
    assert bs["declared"], "기지 선언 목록이 페이로드에 없다"
    assert "상한" in bs["note"], "상한 경고가 페이로드에서 빠졌다"
    # ctyNames 가 없는 상황(verify 파일 없음)에서도 코드로 매칭돼야 한다
    mal = [r for r in bs["rows"] if r["name"] in ("5570", "MALAYSIA")]
    assert mal, f"말레이시아가 기지 행에 없다: {bs['rows']}"
    assert mal[0]["usd"] and mal[0]["yoy"] and mal[0]["yoy"] > 0, mal[0]
    assert bs["wide"] is not None and dm["imp"]["share"] is not None
    assert bs["wide"] > dm["imp"]["share"], \
        "귀속 비중이 한국發 비중보다 커야 한다 (기지를 더한 값이다)"
    # 기지를 표시하는 플래그가 원산지 표에 실려야 화면에서 눈으로 가릴 수 있다
    assert any(o.get("isBase") for o in dm["origins"]), dm["origins"]
    assert not any(o.get("isBase") for o in dm["origins"] if o["cty"] == "5700"), \
        "중국이 기지로 표시됐다"
    print(f"  ✓ 빌드 — 한국發 {dm['imp']['share']}% / 기지 포함 {bs['wide']}% "
          f"[{dm['verdict']['label']}]")


def test_bases_are_pinned_regardless_of_rank():
    """기지는 상위 12개 밖으로 밀려도 저장돼야 한다.

    실측에서 말레이시아는 $202.8M · 2.1% · 9위였다. 지금은 상위 안이지만 한 달
    물량이 비거나 품목을 바꾸면 표에서 사라진다. 그런데 이 축의 목적은 '순위'가
    아니라 '그 물량이 한국發인지 기지發인지'를 가르는 것이다 — 사라지면 질문
    자체가 사라진다.
    """
    src = (ROOT / "scripts" / "run_demand.py").read_text(encoding="utf-8")
    cen = src.split("def collect_census")[1].split("\ndef ")[0]
    code = "\n".join(l for l in cen.splitlines() if not l.lstrip().startswith("#"))
    assert "D.is_base(" in code, "기지 고정 수집이 없다 — 순위에서 빠지면 사라진다"
    assert "top + pinned" in code, "고정분이 실제로 저장 루프에 들어가지 않는다"
    print("  ✓ 기지는 순위와 무관하게 고정 수집")


def test_demand_panel_renders_with_and_without_bases():
    """★ 기지 패널은 **새 분기**다. 한쪽만 보고 넘기면 탭 전체가 죽는다.

    2026-09-30 실측 사고가 정확히 이 모양이었다 — PCB 해외축에서 연결 전 분기에만
    쓰이는 함수가 정의돼 있지 않아 `intlProbes is not defined` 로 탭 클릭이
    아무 반응도 하지 않았다. 연결된 분기만 픽스처로 돌렸기 때문에 통과했다.
    그래서 여기서도 **기지 있음 / 없음 두 분기**를 모두 렌더한다.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:                                  # noqa: BLE001
        print("  – playwright 없음 — 건너뜀")
        return
    import json
    import test_battery as T
    bb, cfg = _bb(), B.load()
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")

    for label, with_base in (("기지 없음", False), ("기지 있음", True)):
        td = Path(tempfile.mkdtemp()); db = td / "r.sqlite"
        months = T._fixture(db)
        rows = []
        for i, p in enumerate(months):
            grow = 1 + 0.03 * i
            rows.append({"source": "census", "series": "8507600030:ALL",
                         "period": p, "value": 400e6 * grow, "unit": "USD"})
            rows.append({"source": "census", "series": "8507600030:KR",
                         "period": p, "value": 160e6 * max(0.2, 1 - 0.03 * i),
                         "unit": "USD"})
            if with_base:
                rows.append({"source": "census", "series": "8507600030:C:5570",
                             "period": p, "value": 30e6 * (1 + 0.09 * i),
                             "unit": "USD"})
                rows.append({"source": "census", "series": "8507600030:C:5700",
                             "period": p, "value": 90e6 * grow, "unit": "USD"})
        with Store(db) as st:
            st.upsert_demand(rows)
            payload = bb.build(st, cfg)
        assert bool(payload["demand"]["bases"]["rows"]) is with_base, label

        boot = {"data/battery.json": payload,
                "data/manifest.json": {"generatedAt": "x", "sectors": [],
                                       "coverage": {}}}
        page = td / "i.html"
        page.write_text(html.replace(
            "<head>", "<head><script>window.__BOOTSTRAP__="
            + json.dumps(boot, ensure_ascii=False) + ";</script>", 1),
            encoding="utf-8")
        errs = []
        with sync_playwright() as pw:
            b = pw.chromium.launch(); pg = b.new_page()
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(page.as_uri()); pg.wait_for_timeout(700)
            pg.click('button[data-key="battery"]', timeout=8000)
            pg.wait_for_timeout(900)
            body = pg.inner_text("#view")
            b.close()
        assert not errs, (label, errs)
        assert "최종 수요 대조" in body, (label, body[:200])
        if with_base:
            assert "한국 기업 해외 생산기지發" in body, label
            assert "원통형" in body, "품목 성격 경고가 렌더되지 않았다"
        else:
            assert "한국 기업 해외 생산기지發" not in body, \
                "기지 관측이 없는데 빈 패널이 떴다"
        print(f"  ✓ 렌더 {label} — JS 오류 0건")


def _eia_fake(total_mode: str, months: int = 60, per_month: int = 900):
    """진짜 EIA 응답 모양의 가짜 서버. total 을 주는 방식만 바꾼다.

    total_mode
      "ok"      — total 을 정수로 준다 (정상)
      "missing" — total 을 아예 안 준다      ← 2026-10-16 · 2026-12-17 실측
      "zero"    — total: 0 으로 준다
      "comma"   — total: "54,000" 처럼 천단위 쉼표 (int() 가 터진다)
    """
    PAGE = 5000
    rows = []
    for mi in range(months):
        per = f"{2021 + mi // 12}-{mi % 12 + 1:02d}"
        for g in range(per_month):
            rows.append({"period": per, "status": "OP",
                         "nameplate-capacity-mw": "1.0", "generatorid": str(g)})
    state = {"calls": 0}

    def fake_get(url, params, tries=2):
        if "/facet/" in url:
            return {"response": {"facets": [{"id": "Batteries", "name": "Batteries"}]}}
        if url.endswith("/data"):
            state["calls"] += 1
            off = int(params.get("offset", 0))
            chunk = rows[off:off + PAGE]
            resp = {"data": chunk}
            if total_mode == "ok":
                resp["total"] = len(rows)
            elif total_mode == "zero":
                resp["total"] = 0
            elif total_mode == "comma":
                resp["total"] = f"{len(rows):,}"
            return {"response": resp}
        # 라우트 메타 — facet 목록과 컬럼. ★ data 는 리스트가 아니라
        # **컬럼명을 키로 하는 딕셔너리**다 (진짜 EIA v2 응답 모양).
        return {"response": {
            "facets": [{"id": "technology"}, {"id": "status"}],
            "data": {"nameplate-capacity-mw": {"alias": "Nameplate Capacity"},
                     "net-summer-capacity-mw": {"alias": "Net Summer Capacity"}},
            "frequency": [{"id": "monthly"}],
            "startPeriod": "2021-01"}}

    return fake_get, state, len(rows)


def test_eia_pagination_does_not_stop_when_total_is_unknown():
    """★ 2026-12-23 실측 사고 — 설치용량 축이 조용히 넉 달 멈춰 있었다.

    증상
      data/demand_verify.json 의 eia 가 `fetched=5000, total=0,
      months=2021-01~2021-12`. 즉 **가장 오래된 5,000행(2021년치)만** 받고
      끊겼다. 2026-10-16 과 2026-12-17 수집에서 재현됐고, 그 사이 수동 실행
      (11-11·11-16)은 total=51504 로 정상이었다 — EIA 가 간헐적으로 total 을
      안 주는 것이다.

    원인
      끝 판정이 `if got >= total or len(recs) < PAGE: break` 였다.
      total 을 못 읽으면 0 이 되는데, **0 이면 `got >= total` 이 항상 참**이라
      첫 페이지에서 멈춘다. 정렬이 period asc 라 남는 건 가장 오래된 구간이다.

    왜 화면에서 안 보였나
      DB 에 지난 성공분이 남아 있어 패널은 값을 그렸다. axes.eia 는 '행이 있나'만
      봤으므로 "정상"이라고 했다. **빈 축보다 나쁜 고장**이다.

    고친 뒤의 계약: total 을 모르는 것은 '다 받았다'가 아니라 '모른다'다.
    끝을 아는 신뢰할 수 있는 신호는 **짧은 페이지**뿐이다.
    """
    rd = _rd()
    cfg = D.load()
    td = Path(tempfile.mkdtemp())

    def run(mode):
        with Store(td / f"{mode}.sqlite") as st:
            orig = rd._get
            rd._get = _eia_fake(mode, months=60, per_month=900)[0]
            try:
                return rd.collect_eia(cfg, st, "test-key-not-real", "2021-01", "2025-12")
            finally:
                rd._get = orig

    good = run("ok")
    assert good["rows"] >= 60, good
    assert good.get("months", "").endswith("2025-12"), good["months"]

    # ★ 여기가 사고 지점 — total 이 없어도 끝까지 받아야 한다
    for mode in ("missing", "zero", "comma"):
        got = run(mode)
        assert got["rows"] == good["rows"], (
            f"total={mode} 에서 {got['rows']}개월만 받았다 "
            f"(정상 {good['rows']}개월) — 첫 페이지에서 끊긴 그 버그다. "
            f"fetched={got.get('fetched')} months={got.get('months')}")
        assert got["months"] == good["months"], (mode, got["months"])
        assert got["fetched"] == good["fetched"], (mode, got["fetched"])
        # total 을 몰랐다는 사실 자체가 진단에 남아야 한다
        if mode != "comma":
            assert got.get("totalKnown") is False, (mode, got.get("totalKnown"))

    src = (ROOT / "scripts" / "run_demand.py").read_text(encoding="utf-8")
    body = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    assert "if got >= total or len(recs) < PAGE" not in body, \
        "옛 종료 조건이 되살아났다 — total 이 0 이면 첫 페이지에서 멈춘다"
    assert "total_known" in body, "total 을 아는지 모르는지를 구분하지 않는다"

    # ★ 그리고 잘린 수집이 **멀쩡한 과거치를 덮어쓰면 안 된다.**
    #   실측에서 1페이지만 받은 실행이 2021년 12개월을 부분합으로 upsert 했다.
    #   수집이 고장나는 것보다, 고장난 수집이 좋은 데이터를 망가뜨리는 쪽이 나쁘다.
    db = td / "guard.sqlite"
    with Store(db) as st:
        st.upsert_demand([{"source": "eia", "series": "capacity",
                           "period": f"{2021 + i // 12}-{i % 12 + 1:02d}",
                           "value": 10000.0 + i, "unit": "MW"} for i in range(60)])
        before = dict(st.demand("eia")["capacity"])
        orig = rd._get
        # 6개월치만 돌려주는 '잘린' 서버
        rd._get = _eia_fake("ok", months=6, per_month=900)[0]
        try:
            out = rd.collect_eia(cfg, st, "test-key-not-real", "2021-01", "2025-12")
        finally:
            rd._get = orig
        after = dict(st.demand("eia")["capacity"])
    assert out.get("skippedUpsert") is True, out
    assert out["rows"] == 0 and out["collected"] == 6 and out["had"] == 60, out
    assert after == before, "잘린 수집이 기존 값을 덮어썼다"
    print(f"  ✓ EIA 페이지네이션 — total 없음/0/쉼표 모두 {good['rows']}개월 완주 "
          f"(옛 코드는 12개월에서 끊겼다)")


def test_stale_axis_is_not_reported_as_normal():
    """값이 찍혀 있어도 **갱신이 멈췄으면** 정상이 아니다.

    수집기가 조용히 실패해도 지난 성공분이 DB 에 남아 패널은 멀쩡해 보인다.
    '행이 있나'가 아니라 '그 행이 최신인가'를 본다.
    """
    b = D.load().lag_budget
    assert b.get("census") and b.get("eia"), b
    # 실측 상태: EIA 2026-08, 기준월 2026-11 → 3개월 정체
    bad = D.staleness("eia", "2026-08", "2026-11", b)
    assert bad["stale"] is True and bad["lag"] == 3, bad
    # 건강할 때의 지연은 통과해야 한다 (공표 주기상 1~2개월은 정상)
    assert D.staleness("eia", "2026-10", "2026-11", b)["stale"] is False
    assert D.staleness("census", "2026-10", "2026-11", b)["stale"] is False
    # 축이 아예 비었으면 '정체'가 아니라 '없음'이다 — 둘을 섞지 않는다
    assert D.staleness("eia", None, "2026-11", b)["stale"] is False
    assert D.months_between("2026-08", "2026-11") == 3
    assert D.months_between("2025-11", "2026-01") == 2
    assert D.months_between("x", "2026-01") is None

    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    assert "멈춘 축" in html, "정체를 화면에 알리지 않는다"
    assert "a.stale" in html and "개월 정체" in html
    assert "최신으로 읽지 마십시오" in html, \
        "멈춘 값을 최신으로 읽지 말라는 경고가 없다"
    print(f"  ✓ 정체 감지 — 예산 {b} · 3개월 정체는 경고, 1~2개월은 정상")


def test_level_only_does_not_claim_census_is_missing():
    """★ 실측: 미국 수입 $3,613.9M 이 찍혀 있는데 판정문이
    "미국 수입 데이터 없이 구분할 수 없습니다. CENSUS_API_KEY 를 넣으면
    갈라집니다" 였다. 키는 이미 있었고 데이터도 있었다 — **없는 문제를 있다고
    말한 것**이고, 사용자는 수집이 멈춘 줄 알았다.

    원인: level_only 분기에 `c is None`(설치용량 YoY 도 없을 것)이 붙어 있어서,
    '수입 있음 + 전년 없음 + 설치용량 YoY 있음' 조합이 demand_ok_partial 로
    떨어졌다. 축이 없는 것과 전년 기저가 없는 것은 전혀 다른 이야기다.
    """
    v = D.attribute(-28.9, None, 14.1, None, 29.7)      # 2026-12 실측값
    assert v["code"] == "level_only", v
    assert "CENSUS_API_KEY" not in v["note"], \
        "데이터가 있는데 키를 넣으라고 한다 — 사용자가 수집 고장으로 읽는다"
    assert "14.1%" in v["note"] and "전년 동기 데이터가 없어" in v["note"]
    # 설치용량 방향은 버리지 않고 같이 말해 준다
    assert "수요 위축은 아닙니다" in v["note"], v["note"]
    # 기존 경로는 그대로여야 한다
    assert D.attribute(-13.0, None, 6.9, None, None)["code"] == "level_only"
    assert D.attribute(-13.0, None, None, None, 35.0)["code"] == "demand_ok_partial"
    assert D.attribute(-13.0, None, None, None, None)["code"] == "partial"
    print("  ✓ 판정 — 전년 기저 없음 ≠ 축 없음 (CENSUS_API_KEY 오안내 제거)")


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    print(f"\n최종 수요 축 검증 — {len(tests)}개\n")
    failed = 0
    for t in tests:
        try:
            t()
        except Exception as exc:                          # noqa: BLE001
            failed += 1
            print(f"  ✗ {t.__name__}: {exc}")
            import traceback; traceback.print_exc()
    print(f"\n{'실패 ' + str(failed) if failed else '전부 통과'} / {len(tests)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
