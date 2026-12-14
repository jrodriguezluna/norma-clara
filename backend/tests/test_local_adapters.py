import threading

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from norma.adapters.local.actions import LocalActionAdapter
from norma.adapters.local.object_store import LocalObjectStore
from norma.adapters.local.sqlite_repo import SqliteRepository
from norma.models import Event, ProposedAction, TeamProfile, Version, WatchSource

SOURCE_IDS = st.from_regex(r"[a-z0-9][a-z0-9_-]{0,20}", fullmatch=True).filter(lambda s: s != "__meta__")
SAFE_TEXT = st.text(min_size=1, max_size=40)

SOURCES = st.builds(
    WatchSource,
    source_id=SOURCE_IDS,
    name=SAFE_TEXT,
    agency=SAFE_TEXT,
    domain=st.sampled_from(["LICITACION", "ADUANA"]),
    source_url=st.just("https://www.aduana.cl/x.pdf"),
    connector_type=st.sampled_from(["CHILE_MP", "CHILE_ADUANA", "MANUAL", "DEMO"]),
    team_profile=st.builds(
        TeamProfile,
        company_role=SAFE_TEXT,
        critical_focus=st.lists(SAFE_TEXT, max_size=3),
        owner_email=st.just("a@b.cl"),
    ),
    last_sha256=st.one_of(st.none(), st.text(alphabet="0123456789abcdef", min_size=64, max_size=64)),
    latest_version_label=st.one_of(st.none(), st.just("v3")),
    current_status=st.sampled_from(["OK", "NOISE_FILTERED", "CRITICAL_CHANGE"]),
    noise_discarded_count=st.integers(min_value=0, max_value=1000),
    demo_cursor=st.integers(min_value=0, max_value=5),
)


# Feature: norma-clara, Property 16: Round trip de persistencia de fuentes (repositorio local)
@settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
@given(SOURCES)
def test_source_round_trip_local(tmp_path, source):
    repo = SqliteRepository(tmp_path / "rt.db")
    repo.put_source(source)
    assert repo.get_source(source.source_id) == source


def _event_with_action(repo: SqliteRepository) -> Event:
    event = Event(
        source_id="s1",
        event_id="evt-20261213T120000Z-abcdef",
        event_type="CRITICAL",
        v1_ts="20261213T110000Z",
        v2_ts="20261213T120000Z",
        stage_stopped="STAGE_3_CRITICAL",
        proposed_actions=[ProposedAction(action_id="act-1", type="DRAFT_EMAIL", target_role="Finanzas")],
    )
    repo.put_event(event)
    return event


# Feature: norma-clara, Property 17: Una sola ejecución bajo solicitudes concurrentes
@settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
@given(st.sampled_from(["DISPATCHED", "DISMISSED"]), st.sampled_from(["DISPATCHED", "DISMISSED"]))
def test_single_transition_under_concurrency(tmp_path, first, second):
    repo = SqliteRepository(tmp_path / f"cc-{first}-{second}.db")
    repo.delete_source_data("s1")
    _event_with_action(repo)
    results: list[bool] = []
    barrier = threading.Barrier(2)

    def worker(to_status: str) -> None:
        barrier.wait()
        results.append(repo.transition_action("s1", "evt-20261213T120000Z-abcdef", "act-1", to_status, {}))

    threads = [threading.Thread(target=worker, args=(s,)) for s in (first, second)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [False, True]
    final = repo.get_event("s1", "evt-20261213T120000Z-abcdef").proposed_actions[0].status
    assert final != "PENDING_APPROVAL"


def test_sqlite_repository_operations(tmp_path):
    repo = SqliteRepository(tmp_path / "ops.db")
    s = WatchSource(source_id="s1", name="n", agency="a", domain="ADUANA", source_url="demo://x",
                    connector_type="DEMO")
    repo.put_source(s)
    assert repo.update_source_version("s1", None, "sha1", "v1", "20261213T000000Z", "OK")
    assert not repo.update_source_version("s1", None, "sha2", "v2", "20261213T000001Z", None)
    assert repo.update_source_version("s1", "sha1", "sha2", "v2", "20261213T000001Z", None)
    got = repo.get_source("s1")
    assert (got.last_sha256, got.latest_version_label, got.latest_version_ts) == ("sha2", "v2", "20261213T000001Z")

    repo.incr_noise("s1")
    repo.incr_noise("s1")
    assert repo.get_source("s1").noise_discarded_count == 2
    assert repo.incr_counter("email_count#2026-12-13") == 1
    assert repo.incr_counter("email_count#2026-12-13") == 2
    repo.put_meta("last_demo_reset_at", "123.0")
    assert repo.get_meta("last_demo_reset_at") == "123.0"
    assert [x.source_id for x in repo.list_sources()] == ["s1"]  # __meta__ excluido

    v = Version(source_id="s1", version_ts="20261213T000001Z", version_label="v2", sha256="sha2",
                s3_raw_key="raw/x", s3_parsed_key="parsed/x", page_count=3, pipeline_outcome="ANALYSIS_FAILED")
    repo.put_version(v)
    try:
        repo.put_version(v)
        raise AssertionError("put_version no debe sobrescribir")
    except FileExistsError:
        pass
    assert repo.find_pending_version("s1", "sha2") == v
    repo.update_version_outcome("s1", v.version_ts, "SUBSTANTIVE_CHANGE")
    assert repo.find_pending_version("s1", "sha2") is None

    for i, ts in enumerate(["2026-12-13T10:00:00Z", "2026-12-13T12:00:00Z", "2026-12-13T11:00:00Z"]):
        repo.put_event(Event(source_id="s1", event_id=f"evt-20261213T00000{i}Z-00000{i}", event_type="NOISE",
                             created_at=ts, v1_ts="a", v2_ts="b", stage_stopped="STAGE_1_DIFF"))
    assert [e.created_at for e in repo.list_events_by_type("NOISE")] == [
        "2026-12-13T12:00:00Z", "2026-12-13T11:00:00Z", "2026-12-13T10:00:00Z"
    ]
    repo.delete_source_data("s1")
    assert repo.list_events_by_type("NOISE") == [] and repo.get_version("s1", v.version_ts) is None


def test_local_object_store_and_adapter(tmp_path):
    store = LocalObjectStore(tmp_path / "s3", "http://localhost:8000")
    repo = SqliteRepository(tmp_path / "a.db")
    repo.put_source(WatchSource(source_id="s1", name="n", agency="a", domain="ADUANA",
                                source_url="https://x", connector_type="MANUAL"))
    store.put("raw/s1/a.pdf", b"%PDF-1.4", "application/pdf")
    assert store.exists("raw/s1/a.pdf") and store.get("raw/s1/a.pdf") == b"%PDF-1.4"
    assert store.presigned_url("raw/s1/a.pdf").endswith("/api/local-files/raw/s1/a.pdf")
    assert not store.exists("../escape")

    adapter = LocalActionAdapter(store, repo)
    ctx = {"source_id": "s1", "event_id": "evt-1", "action_id": "act-1"}
    r = adapter.draft_email("Asunto", "Cuerpo", "a@b.cl", ctx)
    assert r["artifact_key"] == "outbox/s1/evt-1/act-1.eml" and b"Subject: Asunto" in store.get(r["artifact_key"])
    r = adapter.create_deadline_event("Plazo", "2027-03-15", "desc", "a@b.cl", {**ctx, "action_id": "act-2"})
    ics = store.get(r["artifact_key"]).decode()
    assert "DTSTART;VALUE=DATE:20270315" in ics and "SUMMARY:Plazo" in ics
    adapter.update_checklist("s1", "Revisar garantía", "HIGH", "https://x", {**ctx, "action_id": "act-3"})
    assert repo.get_source("s1").checklist[0].item_label == "Revisar garantía"
    assert store.delete_prefix("outbox/s1/") == 2


def test_sqlite_check_runs_order_and_retention(tmp_path):
    from norma.models import CheckResult, CheckRun

    repo = SqliteRepository(tmp_path / "r.db")
    old = CheckRun(trigger="SCHEDULED", started_at="2020-01-01T00:00:00Z")
    repo.put_check_run(old)
    a = CheckRun(trigger="SCHEDULED", started_at="2099-01-01T00:00:00Z", results=[CheckResult(source_id="s", outcome="NO_CHANGE")])
    b = CheckRun(trigger="MANUAL", started_at="2099-01-02T00:00:00Z")
    repo.put_check_run(a)
    repo.put_check_run(b)
    # La de 2020 se borró al escribir (más de 90 días).
    assert [r.run_id for r in repo.list_check_runs()] == [b.run_id, a.run_id]
    assert [r.run_id for r in repo.list_check_runs(before=b.started_at)] == [a.run_id]
