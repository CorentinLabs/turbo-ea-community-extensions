import io
import stat
import zipfile

from community.archive import member_name_problem, read_zip


def zip_bytes(members, compression=zipfile.ZIP_DEFLATED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as zf:
        for info, data in members:
            zf.writestr(info, data)
    return buf.getvalue()


def test_clean_archive_reads():
    members, problems = read_zip(zip_bytes([("a.txt", b"hi"), ("d/b.json", b"{}")]), "x")
    assert problems == [] and members == {"a.txt": b"hi", "d/b.json": b"{}"}


def test_path_traversal_is_refused():
    members, problems = read_zip(zip_bytes([("../../etc/passwd", b"x")]), "x")
    assert members == {} and any("traversal" in p for p in problems)


def test_absolute_and_backslash_and_drive_paths_are_refused():
    for name in ("/etc/passwd", "a\\..\\b", "C:/x"):
        assert member_name_problem(name), name


def test_duplicate_member_names_are_refused():
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        data = zip_bytes([("a.txt", b"1"), ("a.txt", b"2")])
    members, problems = read_zip(data, "x")
    assert members == {} and any("duplicate" in p for p in problems)


def test_case_folded_duplicates_are_refused():
    _, problems = read_zip(zip_bytes([("A.txt", b"1"), ("a.txt", b"2")]), "x")
    assert any("only by case" in p for p in problems)


def test_symlink_member_is_refused():
    info = zipfile.ZipInfo("link")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    members, problems = read_zip(zip_bytes([(info, b"/etc/passwd")]), "x")
    assert members == {} and any("symbolic link" in p for p in problems)


def test_zip_bomb_ratio_is_refused():
    members, problems = read_zip(zip_bytes([("bomb.json", b"0" * (2 * 1024 * 1024))]), "x")
    assert members == {} and any("compression ratio" in p for p in problems)


def test_small_compressible_file_is_fine():
    _, problems = read_zip(zip_bytes([("small.json", b"0" * 4000)]), "x")
    assert problems == []


def test_nested_archive_is_refused_by_name_and_by_content():
    inner = zip_bytes([("x", b"y")])
    _, p1 = read_zip(zip_bytes([("inner.zip", inner)]), "x")
    _, p2 = read_zip(zip_bytes([("innocent.json", inner)]), "x")
    assert any("nested archive" in p for p in p1)
    assert any("nested archive" in p for p in p2)


def test_nested_archive_allowed_where_the_caller_says():
    inner = zip_bytes([("x", b"y")])
    _, problems = read_zip(
        zip_bytes([("wheels/a.whl", inner)]), "x", nested_ok=lambda n: n.startswith("wheels/")
    )
    assert problems == []


def test_member_count_and_total_size_caps():
    many = zip_bytes([(f"f{i}", b"x") for i in range(20)])
    assert read_zip(many, "x", max_members=10)[1]
    big = zip_bytes([("a", bytes(range(256)) * 400)], compression=zipfile.ZIP_STORED)
    assert read_zip(big, "x", max_unpacked=1000)[1]


def test_data_before_first_member_is_refused():
    _, problems = read_zip(b"#!/bin/sh\n" + zip_bytes([("a", b"b")]), "x")
    assert any("polyglot" in p for p in problems)


def test_not_a_zip():
    assert read_zip(b"nope", "x")[1]


def test_lying_size_header_is_caught():
    data = bytearray(zip_bytes([("a.txt", b"hello world")], compression=zipfile.ZIP_STORED))
    data[data.find(b"hello")] = ord("j")  # corrupt content; CRC no longer matches
    members, problems = read_zip(bytes(data), "x")
    assert members == {} and problems
