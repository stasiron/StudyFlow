import time

from studyflow import jobs


def test_phases_and_history(proj):
    job = jobs._register(jobs.Job("download", "Pobieranie modelu small"))

    def run(j):
        j.set_stage("Pobieranie modelu Whisper small")
        time.sleep(0.05)
        j.set_stage("Pobieranie modelu Whisper small")  # ten sam etap — bez nowej fazy
        j.set_stage("Model wyrównania (pl)")
        time.sleep(0.02)

    jobs._execute(job, run)
    t = job.timings()
    assert [p["name"] for p in t["phases"]] == ["Pobieranie modelu Whisper small", "Model wyrównania (pl)"]
    assert t["phases"][0]["secs"] >= 0.04
    assert t["took"] >= 0.06 and t["wait"] >= 0

    hist = jobs.read_history(proj.root)
    assert hist[0]["id"] == job.id and hist[0]["status"] == "done"
    assert hist[0]["timings"]["phases"][1]["name"] == "Model wyrównania (pl)"


def test_history_newest_first_and_error(proj):
    a = jobs._register(jobs.Job("lesson", "A"))
    jobs._execute(a, lambda j: None)
    b = jobs._register(jobs.Job("lesson", "B"))

    def boom(j):
        raise RuntimeError("nie wyszło")

    jobs._execute(b, boom)
    hist = jobs.read_history(proj.root, limit=10)
    assert [h["title"] for h in hist] == ["B", "A"]
    assert hist[0]["status"] == "error" and "nie wyszło" in hist[0]["error"]
