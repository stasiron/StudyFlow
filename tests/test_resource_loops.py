"""Pętle w tle nie mogą w kółko powtarzać kosztownej pracy (ffmpeg, kopiowanie, przebudowa strony)."""
import os

from studyflow import importer, site


def test_failed_import_not_retried_until_file_changes(proj, monkeypatch, tmp_path):
    drop = proj.root / "_wrzuc_nagrania"
    f = drop / "zajecia.mp3"
    f.write_bytes(b"x" * 100)
    calls = []

    def boom(path, move=False):
        calls.append(path)
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(importer, "import_file", boom)
    w = importer.FolderWatcher()
    for _ in range(6):  # pierwszy obieg: rozmiar się „ustala”, potem jedna próba i koniec
        w._tick()
    assert len(calls) == 1
    f.write_bytes(b"y" * 200)  # plik się zmienił → nowa próba
    os.utime(f, (1, 1))
    for _ in range(4):
        w._tick()
    assert len(calls) == 2


def test_locked_file_gives_up_after_limit(proj, monkeypatch):
    f = proj.root / "_wrzuc_nagrania" / "zajecia.mp3"
    f.write_bytes(b"x" * 100)
    calls = []

    def locked(path, move=False):
        calls.append(path)
        raise PermissionError("zablokowany")

    monkeypatch.setattr(importer, "import_file", locked)
    monkeypatch.setattr(importer.FolderWatcher, "LOCKED_TRIES", 3)
    w = importer.FolderWatcher()
    for _ in range(10):
        w._tick()
    assert len(calls) == 3


def test_failed_copy_leaves_no_partial_file(proj, monkeypatch):
    src = proj.root.parent / "nagranie.mp3"
    src.write_bytes(b"abc" * 1000)
    monkeypatch.setattr(importer.media, "probe", lambda p: {"duration": None, "created": None})

    def bad_copy(a, b):
        open(b, "wb").write(b"abc")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(importer.shutil, "copy2", bad_copy)
    try:
        importer.import_file(src, store=proj)
    except OSError:
        pass
    assert not list((proj.root / "inbox").iterdir())
    assert src.exists()


def test_lesson_watcher_does_not_loop_on_failed_rebuild(proj, monkeypatch):
    calls = []

    def bad_rebuild(*a, **k):
        calls.append(1)
        raise RuntimeError("zepsuta lekcja")

    monkeypatch.setattr(site, "rebuild", bad_rebuild)
    w = site.LessonWatcher()
    lessons = proj.root / "przedmioty" / "fiz" / "wyklad" / "lessons"
    lessons.mkdir(parents=True)
    w._sig = w._signature()
    (lessons / "l1.html").write_text("<p>1</p>", encoding="utf-8")
    # trzy obiegi pętli bez zmian w plikach → przebudowa tylko raz
    n = {"i": 0}

    def wait(t):
        n["i"] += 1
        return n["i"] > 4

    monkeypatch.setattr(w._stop, "wait", wait)
    w._run()
    assert len(calls) == 1
