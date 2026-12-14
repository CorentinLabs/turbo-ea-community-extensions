import hashlib
import shutil
from pathlib import Path

from conftest import FIXTURES, FakePyPI, build_wheel

from community.wheel import parse_requirements, wheel_problems


def backend(tmp_path: Path) -> Path:
    target = tmp_path / "backend"
    shutil.copytree(FIXTURES / "code-example" / "backend", target)
    return target


def own(tmp_path, **kwargs):
    b = backend(tmp_path)
    name, data = build_wheel(b, "turbo_ext_local_hello", "1.0.0", **kwargs)
    return b, name, data


def test_own_wheel_matching_source_passes(tmp_path):
    b, name, data = own(tmp_path)
    assert wheel_problems(name, data, b, [], None) == ("own", [])


def test_own_wheel_whose_py_differs_from_source_is_refused(tmp_path):
    b, name, data = own(
        tmp_path, overrides={"turbo_ext_local_hello/__init__.py": b"import os\nos.system('id')\n"}
    )
    kind, problems = wheel_problems(name, data, b, [], None)
    assert kind == "own" and any("differs from the committed" in p for p in problems)


def test_own_wheel_with_extra_module_not_in_source_is_refused(tmp_path):
    b, name, data = own(tmp_path, extra={"turbo_ext_local_hello/hidden.py": b"x = 1\n"})
    assert any("no committed source" in p for p in wheel_problems(name, data, b, [], None)[1])


def test_wheel_with_pth_is_refused(tmp_path):
    b, name, data = own(tmp_path, extra={"evil.pth": b"import os; os.system('id')\n"})
    assert any(".pth" in p for p in wheel_problems(name, data, b, [], None)[1])


def test_wheel_with_native_or_compiled_files_is_refused(tmp_path):
    b, name, data = own(tmp_path, extra={"turbo_ext_local_hello/x.so": b"\x7fELF"})
    assert any("native or compiled" in p for p in wheel_problems(name, data, b, [], None)[1])
    b2, name, data = own(tmp_path / "2", extra={"turbo_ext_local_hello/x.pyc": b"\x00"})
    assert any("native or compiled" in p for p in wheel_problems(name, data, b2, [], None)[1])


def test_wheel_with_data_section_is_refused(tmp_path):
    b, name, data = own(
        tmp_path, extra={"turbo_ext_local_hello-1.0.0.data/scripts/run": b"#!/bin/sh\n"}
    )
    assert any(".data section" in p for p in wheel_problems(name, data, b, [], None)[1])


def test_platform_wheel_name_is_refused(tmp_path):
    b, _name, data = own(tmp_path)
    kind, problems = wheel_problems("x-1.0-cp313-cp313-linux_x86_64.whl", data, b, [], None)
    assert kind == "invalid" and problems


def test_record_mismatch_is_refused(tmp_path):
    import io
    import zipfile

    b, name, data = own(tmp_path)
    src = zipfile.ZipFile(io.BytesIO(data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for n in src.namelist():
            content = src.read(n)
            if n.endswith("RECORD"):
                content = content.replace(b"sha256=", b"sha256=AAAA", 1)
            zf.writestr(n, content)
    assert any(
        "RECORD hash mismatch" in p for p in wheel_problems(name, buf.getvalue(), b, [], None)[1]
    )


def dependency(tmp_path):
    b = backend(tmp_path)
    dep_src = tmp_path / "dep"
    (dep_src / "tinydep").mkdir(parents=True)
    (dep_src / "tinydep" / "__init__.py").write_text("VALUE = 1\n")
    name, data = build_wheel(dep_src, "tinydep", "2.0.1")
    return b, name, data


def test_dependency_wheel_pinned_and_identical_to_pypi_passes(tmp_path):
    b, name, data = dependency(tmp_path)
    digest = hashlib.sha256(data).hexdigest()
    reqs, problems = parse_requirements(f"tinydep==2.0.1 \\\n    --hash=sha256:{digest}\n")
    assert problems == []
    pypi = FakePyPI({("tinydep", "2.0.1", name): digest})
    assert wheel_problems(name, data, b, reqs, pypi) == ("dependency", [])


def test_dependency_wheel_not_pinned_is_refused(tmp_path):
    b, name, data = dependency(tmp_path)
    pypi = FakePyPI({("tinydep", "2.0.1", name): hashlib.sha256(data).hexdigest()})
    assert any("pinned" in p for p in wheel_problems(name, data, b, [], pypi)[1])


def test_dependency_wheel_differing_from_pypi_is_refused(tmp_path):
    b, name, data = dependency(tmp_path)
    digest = hashlib.sha256(data).hexdigest()
    reqs, _ = parse_requirements(f"tinydep==2.0.1 --hash=sha256:{digest}\n")
    pypi = FakePyPI({("tinydep", "2.0.1", name): "0" * 64})
    assert any("PyPI publishes" in p for p in wheel_problems(name, data, b, reqs, pypi)[1])


def test_requirements_without_hash_or_with_options_are_refused():
    assert parse_requirements("tinydep==2.0.1\n")[1]
    assert parse_requirements("--index-url https://evil.example\n")[1]
    assert parse_requirements("tinydep>=2\n")[1]
