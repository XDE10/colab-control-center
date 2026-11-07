from io import BytesIO
from colab_control import fonts


class FakeResponse(BytesIO):
    pass


def test_font_install_on_device_only(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path))
    monkeypatch.setattr(fonts,'urlopen',lambda request,timeout:FakeResponse(b'wOF2'+b'FONT' * 2500))
    target,msg=fonts.install_anthropic_sans()
    assert target.parent == tmp_path/'colab-cli-control-center'/'fonts'
    assert target.name=='anthropic-sans.woff2'
    assert target.read_bytes().startswith(b'wOF2')
    assert fonts.available_font()==target
    again,msg=fonts.install_anthropic_sans()
    assert again==target


def test_invalid_font_is_not_installed(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path))
    monkeypatch.setattr(fonts,'urlopen',lambda request,timeout:FakeResponse(b'<html>not a font</html>'*300))
    try:
        fonts.install_anthropic_sans()
        assert False, 'should fail'
    except RuntimeError:
        pass
    assert fonts.available_font() is None
