"""Bağımsız worker: python -m server.worker.main"""
import logging
import multiprocessing as mp
import signal
import time

from server import database as db
from server.config import get_settings
from server.utils.files import cleanup_old
from server.utils.logging import setup_logging
from server.worker.processor import GENERIC_MSG, build_context, run_job

log = logging.getLogger("worker")
TIMEOUT_MSG = "Çözüm çok uzun sürdü, lütfen tekrar deneyin."


def _child(job: dict) -> None:
    setup_logging("worker")
    run_job(job, build_context())


def tick(procs: dict) -> None:
    """Biten/zaman aşımına uğrayan işleri topla, boş slot varsa yeni iş başlat."""
    s = get_settings()
    for jid, (p, started) in list(procs.items()):
        if p.is_alive() and time.time() - started > s.JOB_TIMEOUT:
            log.error("job %s zaman aşımı", jid)
            p.terminate()
            p.join(5)
            db.fail_job(jid, TIMEOUT_MSG, f"JOB_TIMEOUT={s.JOB_TIMEOUT}s aşıldı")
        if not p.is_alive():
            p.join()
            db.fail_job(jid, GENERIC_MSG, f"işlem süreci beklenmedik çıktı (kod {p.exitcode})")  # işi bitirmişse etkisiz
            del procs[jid]
    while len(procs) < s.MAX_WORKERS:
        job = db.claim_job()
        if job is None:
            break
        p = mp.get_context("spawn").Process(target=_child, args=(job,), daemon=True)
        p.start()
        procs[job["id"]] = (p, time.time())
        log.info("job %s başladı", job["id"])


def main() -> None:
    setup_logging("worker")
    db.init_db()
    stop = []
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.append(1))
    procs: dict = {}
    if db.recover_expired(all_processing=True):  # tek worker: açılışta yarım kalan her iş sahipsizdir
        log.warning("yarım kalan işler kuyruğa alındı")
    last_recover, last_clean = time.time(), 0.0
    log.info("worker başladı (MAX_WORKERS=%d)", get_settings().MAX_WORKERS)
    while not stop:
        now = time.time()
        if now - last_recover > 30:
            if db.recover_expired():
                log.warning("lease süresi geçmiş işler kurtarıldı")
            last_recover = now
        if now - last_clean > 3600:
            cleanup_old()
            last_clean = now
        try:
            tick(procs)
        except Exception:
            log.exception("tick hatası")
        time.sleep(1)
    for p, _ in procs.values():  # işler processing kalır; lease dolunca yeniden kuyruğa girer
        p.terminate()
    log.info("worker kapandı")


if __name__ == "__main__":
    main()
