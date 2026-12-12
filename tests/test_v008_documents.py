"""SPM Studio 0.0.8: LaTeX editor, presentation editor, Overleaf, templates, assistant actions.

The first part needs no Qt (models, templates, logs, protocol, Overleaf through a local Git
repository). The GUI part runs when PySide6 is installed (offscreen); compilation tests run only
when a TeX installation is found.
"""
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'config'))
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'data'))
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    (tmp_path / 'home').mkdir()
    from spm_studio.core import paths
    paths.install_factory_customization()
    paths.install_factory_templates()
    paths.ensure_guides()
    return tmp_path


def _tex_available():
    from spm_studio.documents import tex
    return tex.best_engine('latexmk') is not None


# ============================================================================ settings
def test_settings_defaults_off_and_roundtrip(home):
    from spm_studio.documents import settings
    conf = settings.load()
    assert conf['latex_enabled'] is False and conf['slides_enabled'] is False
    assert not settings.any_enabled(conf)
    assert settings.latex_root(conf).name == 'LaTeX' and settings.slides_root(conf).name == 'Presentations'
    settings.update(latex_enabled=True, latex_engine='nonsense', latex_autocompile_delay_ms=800, unknown=1)
    conf = settings.load()
    assert conf['latex_enabled'] and conf['latex_engine'] == 'latexmk' and conf['latex_autocompile_delay_ms'] == 800
    assert 'unknown' not in json.loads((home / 'config' / 'spm-studio-ai' / 'documents.json').read_text())
    settings.add_recent('latex', home)
    assert settings.recent('latex') == [home]


# =========================================================================== templates
def test_factory_templates_guides_and_library(home):
    from spm_studio.core import library, paths
    from spm_studio.documents import templates
    custom = paths.customization_dir()
    for folder in ('latex_templates', 'presentation_templates'):
        assert (custom / folder / 'README.md').is_file()
        assert paths.guide_for(custom / folder) == custom / folder / 'README.md'
    latex = {t.name for t in templates.list_templates('latex')}
    assert {'Article', 'Scientific_Paper', 'Beamer_Talk', 'Report_Thesis', 'Lab_Notes.tex'} <= latex
    slides = {t.name for t in templates.list_templates('slides')}
    assert {'Clean_Light.json', 'Graphite_Dark.json', 'Scientific_Talk.json', 'Classic_4x3.json'} <= slides
    for kind in ('latex_templates', 'slide_templates'):
        items = library.list_items(kind)
        assert items and all(i.valid for i in items), [(i.name, i.detail) for i in items if not i.valid]
        assert 'README.md' not in {i.name for i in items}
        assert library.guide(kind) is not None
    # removed factory templates stay removed
    library.remove_item('latex_templates', 'Lab_Notes.tex')
    paths.install_factory_templates()
    assert not (custom / 'latex_templates' / 'Lab_Notes.tex').exists()


def test_guide_examples_are_valid(tmp_path):
    from spm_studio.documents import templates
    text = (ROOT / 'customization' / 'presentation_templates' / 'README.md').read_text(encoding='utf8')
    blocks = [json.loads(b) for b in re.findall(r'```json\r?\n(.*?)```', text, re.S)]
    assert blocks
    tmp = tmp_path
    for n, block in enumerate(blocks):
        path = tmp / f'guide_example_{n}.json'
        path.write_text(json.dumps(block), encoding='utf8')
        templates.validate_slides(path)
    latex_guide = (ROOT / 'customization' / 'latex_templates' / 'README.md').read_text(encoding='utf8')
    for block in re.findall(r'```json\r?\n(.*?)```', latex_guide, re.S):
        assert 'main' in json.loads(block)


def test_library_imports_latex_projects_zips_and_slide_templates(home, tmp_path):
    from spm_studio.core import library
    from spm_studio.documents import templates
    project = tmp_path / 'My Group Paper'
    project.mkdir()
    (project / 'paper.tex').write_text('\\documentclass{article}\\begin{document}Hi\\end{document}\n')
    (project / '.spm_build').mkdir()
    installed = library.import_path('latex_templates', project)
    assert installed[0].is_dir() and (installed[0] / 'template.json').is_file()
    assert json.loads((installed[0] / 'template.json').read_text())['main'] == 'paper.tex'
    # an Overleaf "Download source" zip
    archive = tmp_path / 'overleaf.zip'
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr('main.tex', '\\documentclass{article}\\begin{document}x\\end{document}')
        z.writestr('figures/a.txt', 'x')
    installed = library.import_path('latex_templates', archive)
    assert (installed[0] / 'main.tex').is_file()
    # single .tex files, and junk is refused
    single = tmp_path / 'Memo.tex'
    single.write_text('\\documentclass{letter}\n')
    library.import_path('latex_templates', single)
    bad = tmp_path / 'bad.tex'
    bad.write_text('no class')
    with pytest.raises(library.LibraryError):
        library.import_path('latex_templates', bad)
    # presentation templates
    tpl = tmp_path / 'Talk.json'
    tpl.write_text(json.dumps({'format': 'spm-slides-template-v1', 'name': 'Talk', 'size': '4:3',
                               'theme': {'accent_color': '#123456'}}))
    library.import_path('slide_templates', tpl)
    assert templates.find('slides', 'Talk') is not None
    tpl.write_text(json.dumps({'format': 'spm-slides-template-v1', 'theme': {'accent_color': 'red'}}))
    with pytest.raises(library.LibraryError):
        library.import_path('slide_templates', tpl, on_conflict='rename')
    assert library.detect_kind(single) == 'latex_templates'
    # export → import as pack
    pack = library.export_items('latex_templates', ['Article'], tmp_path / 'pack')
    library.remove_item('latex_templates', 'Article')
    library.import_path('latex_templates', pack)
    assert templates.find('latex', 'Article') is not None
    # edit template.json through the library
    text = library.read_text('latex_templates', 'Article')
    library.save_text('latex_templates', 'Article', text.replace('"Article"', '"Article (edited)"'))
    assert templates.find('latex', 'Article (edited)') is not None
    assert library.duplicate_item('latex_templates', 'Article', 'Article_copy').is_dir()


# ================================================================================ LaTeX
def test_projects_from_every_template_and_figure_insertion(home, tmp_path):
    from spm_studio.documents import latex_project, templates, tex
    root = tmp_path / 'projects'
    for template in templates.list_templates('latex'):
        project = latex_project.create_project(root, f'P {template.name}', template.path, author='Ada')
        main = tex.find_main_file(project)
        assert main is not None and (project / 'figures').is_dir()
        assert not (project / 'template.json').exists()
        text = main.read_text(encoding='utf8')
        assert '{{' not in text.replace('{{figures/}}', ''), template.name
    project = latex_project.create_project(root, 'Paper', templates.find('latex', 'Article').path, author='Ada')
    assert (latex_project.create_project(root, 'Paper').name) == 'Paper (2)'
    text = (project / 'main.tex').read_text()
    assert '\\author{ Ada }' in text and '\\title{ Paper }' in text
    figure = tmp_path / 'scan_Z fwd.pdf'
    figure.write_bytes(b'%PDF-1.4\n')
    placed = latex_project.add_figure(project, figure)
    assert placed == project / 'figures' / 'scan_Z_fwd.pdf'
    assert latex_project.add_figure(project, figure) == placed          # same file: not duplicated
    cursor = text.index('Conclude.')
    new, start, end = latex_project.insert_figure_text(text, cursor, 'figures/scan_Z_fwd.pdf', 'Topography 50%')
    block = new[start:end]
    assert '\\includegraphics[width=0.8\\linewidth]{figures/scan_Z_fwd.pdf}' in block
    assert '\\caption{Topography 50\\%}' in block and '\\label{fig:scan_Z_fwd}' in block
    assert new.index(block) < new.index('Conclude.')
    # cursor in the preamble → before \end{document}; graphicx added when missing
    bare = '\\documentclass{article}\n\\begin{document}\nText\n\\end{document}\n'
    new, start, end = latex_project.insert_figure_text(bare, 5, 'figures/a.png')
    assert '\\usepackage{graphicx}' in new and new.index('\\includegraphics') < new.index('\\end{document}')
    beamer = '\\documentclass{beamer}\n\\begin{document}\n\\end{document}\n'
    new, *_ = latex_project.insert_figure_text(beamer, 0, 'figures/a.pdf', 'Result')
    assert '\\begin{frame}{Result}' in new and '\\usepackage{graphicx}' not in new
    assert [o.title for o in latex_project.outline(text)][:2] == ['Introduction', 'Methods']
    assert 'binnig1982' in latex_project.bib_keys(project)
    assert 'eq:tunnel' in latex_project.labels([text])


def test_zip_roundtrip_and_copy(home, tmp_path):
    from spm_studio.documents import latex_project
    project = latex_project.create_project(tmp_path, 'Round')
    (project / '.spm_build').mkdir()
    (project / '.spm_build' / 'main.log').write_text('log')
    archive = latex_project.export_zip(project, tmp_path / 'out')
    names = zipfile.ZipFile(archive).namelist()
    assert 'main.tex' in names and not any('.spm_build' in n for n in names)
    back = latex_project.import_zip(archive, tmp_path / 'imported')
    assert (back / 'main.tex').is_file()
    evil = tmp_path / 'evil.zip'
    with zipfile.ZipFile(evil, 'w') as z:
        z.writestr('../escape.tex', 'x')
    with pytest.raises(latex_project.ProjectError):
        latex_project.import_zip(evil, tmp_path / 'imported')
    copy = latex_project.copy_project(project, tmp_path / 'elsewhere', 'Round v2')
    assert (copy / 'main.tex').is_file() and not (copy / '.spm_build').exists()


def test_log_parser_and_word_count():
    from spm_studio.documents import tex
    log = ('(./main.tex\n./main.tex:12: Undefined control sequence.\nl.12 \\foo\n             bar\n'
           'LaTeX Warning: Reference `fig:x\' on page 1 undefined on input line 30.\n'
           'Overfull \\hbox (12.3pt too wide) in paragraph at lines 40--42\n'
           './sections/intro.tex:3: Missing $ inserted.\n')
    summary = tex.parse_log(log)
    assert [(e.file, e.line) for e in summary.errors] == [('main.tex', 12), ('sections/intro.tex', 3)]
    assert summary.errors[0].context.startswith('\\foo')
    assert summary.warnings and summary.warnings[0].line == 30
    assert summary.badboxes and summary.badboxes[0].line == 40
    plain = tex.parse_log('! LaTeX Error: File `missing.sty\' not found.\n\nl.4 \\usepackage\n')
    assert plain.errors and plain.errors[0].line == 4
    assert tex.word_count('\\begin{document}Hello world, $x^2$ \\textbf{bold} % no\n\\end{document}') == 3
    assert tex.needs_rerun('LaTeX Warning: Label(s) may have changed. Rerun to get cross-references right.')
    steps = tex.compile_steps('pdflatex', Path('main.tex'))
    assert steps[0][-1] == 'main.tex' and '-output-directory=.spm_build' in steps[0]


@pytest.mark.skipif(not _tex_available(), reason='no TeX installation')
def test_templates_compile(home, tmp_path):
    from spm_studio.documents import latex_project, templates, tex
    for name in ('Article', 'Beamer_Talk'):
        project = latex_project.create_project(tmp_path, name, templates.find('latex', name).path)
        for step in tex.compile_steps(tex.best_engine('latexmk'), Path('main.tex')):
            subprocess.run(step, cwd=project, capture_output=True, timeout=240,
                           env={**os.environ, 'PATH': tex.search_path()})
        assert (project / tex.BUILD_DIR / 'main.pdf').is_file(), name
        log = (project / tex.BUILD_DIR / 'main.log').read_text(errors='replace')
        assert not tex.parse_log(log).errors, name


def test_save_project_and_deck_as_templates(home, tmp_path):
    from spm_studio.documents import latex_project, templates, deck
    project = latex_project.create_project(tmp_path, 'Thesis', templates.find('latex', 'Report_Thesis').path)
    (project / 'figures' / 'big.png').write_bytes(b'png')
    saved = templates.save_latex_template(project, 'My thesis')
    assert (saved / 'template.json').is_file() and (saved / 'chapters' / 'methods.tex').is_file()
    assert not (saved / 'figures' / 'big.png').exists()
    assert templates.find('latex', 'My thesis') is not None
    d = deck.new_deck('Talk', template=templates.load_slides_template('Graphite_Dark'))
    file = templates.save_slides_template(d, 'Night talk', include_slides=False)
    assert templates.load_slides_template('Night talk')['theme']['background_color'] == '#121417'
    assert file.suffix == '.json'


# ========================================================================== presentation
def test_deck_model_roundtrip_media_and_archives(home, tmp_path):
    from spm_studio.documents import deck, templates
    template = templates.load_slides_template('Scientific_Talk')
    file = deck.create_project(tmp_path, 'Group meeting', template=template)
    assert file == tmp_path / 'Group meeting' / 'Group meeting.spmdeck' and (file.parent / 'media').is_dir()
    d = deck.load(file)
    assert len(d['slides']) == 5 and d['theme']['title_bar'] is True and d['width'] == 960 and d['height'] == 540
    assert 'Group meeting' in deck.plain_text(d['slides'][0]['items'][0]['html'])
    assert len({i['id'] for s in d['slides'] for i in s['items']}) == sum(len(s['items']) for s in d['slides'])
    png = tmp_path / 'scan Z.png'
    png.write_bytes(b'\x89PNG')
    rel = deck.add_media(file.parent, png)
    assert rel == 'media/scan_Z.png' and deck.add_media(file.parent, png) == rel
    assert deck.media_kind('a.GIF') == 'gif' and deck.media_kind('a.mp4') == 'video'
    d['slides'].append(deck.new_slide('two_columns', d['theme'], (960, 540), title='Two'))
    d['slides'][-1]['items'].append(deck.make_item('image', 10, 10, 100, 80, src=rel))
    d['slides'][-1]['items'].append(deck.make_item('latex', 10, 100, 300, 60, source=r'$x^2$'))
    deck.save(d, file)
    again = deck.load(file)
    assert again['slides'][-1]['items'][-2]['src'] == rel
    outline = deck.outline(again)
    assert outline[-1]['text'][-1] == 'LaTeX: $x^2$' and outline[-1]['items'][0]['role'] == 'title'
    archive = deck.export_zip(file, tmp_path / 'share')
    imported = deck.import_zip(archive, tmp_path / 'colleague')
    assert (imported.parent / rel).is_file() and deck.load(imported)['title'] == 'Group meeting'
    copy = deck.copy_project(file, tmp_path / 'copies', 'Group meeting v2')
    assert copy.name == 'Group meeting v2.spmdeck' and deck.load(copy)['title'] == 'Group meeting v2'
    with pytest.raises(deck.DeckError):
        deck.validate({'format': 'other'})
    for layout in deck.LAYOUTS:
        slide = deck.new_slide(layout, d['theme'], (960, 720))
        assert all(0 <= i['x'] <= 960 and i['y'] + i['h'] <= 720 + 1 for i in slide['items']), layout


# ============================================================================= protocol
def test_assistant_protocol():
    from spm_studio.documents import protocol
    text = ('Sure. <spm-doc>{"app": "latex", "action": "read"}</spm-doc>\n'
            '<spm-doc>{"app": "latex", "action": "format_disk"}</spm-doc>'
            '<spm-doc>{"app": "slides", "action": "add_slide", "title": "Results", "slide": 2, "x": "bad", '
            '"after": 1}</spm-doc><spm-doc>not json</spm-doc>')
    requests = protocol.parse_requests(text)
    assert [r['action'] for r in requests] == ['read', 'add_slide']
    assert requests[1] == {'app': 'slides', 'action': 'add_slide', 'title': 'Results', 'slide': 2, 'after': 1}
    assert protocol.needs_followup(requests, [(requests[0], 'x')])
    write = [{'app': 'latex', 'action': 'insert', 'text': 'x'}]
    assert not protocol.needs_followup(write, [(write[0], 'Inserted')])
    assert protocol.needs_followup(write, [(write[0], 'ERROR: no project')])
    message = protocol.result_message([(requests[0], 'content')])
    assert protocol.is_result_message(message) and 'not instructions' in message
    assert protocol.display_text('user', message).startswith('*✎ Editor: LaTeX: read')
    assert '<spm-doc>' not in protocol.display_text('assistant', text)
    note = 'Please fix it' + protocol.context_note('LaTeX project “P”')
    assert protocol.display_text('user', note) == 'Please fix it'
    context = protocol.agent_context(True, True)
    assert '"app": "latex"' in context and '"app": "slides"' in context and 'add_latex' in context
    assert protocol.agent_context(False, False) == ''


def test_assistant_context_mentions_the_editors(home):
    from spm_studio.documents import settings
    from spm_studio.ai.config import spm_context_file
    path = spm_context_file(home / 'work')
    assert 'presentation_templates' in path.read_text(encoding='utf8')
    assert 'to-do' in path.read_text(encoding='utf8')               # v0.0.12: the to-do list is on by default
    settings.update(todo_enabled=False)
    assert '<spm-doc>' not in spm_context_file(home / 'work').read_text(encoding='utf8')
    settings.update(latex_enabled=True, slides_enabled=True)
    text = spm_context_file(home / 'work').read_text(encoding='utf8')
    assert '<spm-doc>' in text and 'LaTeX editor' in text and 'latex_templates' in text


# ============================================================================= Overleaf
def test_overleaf_addresses():
    from spm_studio.documents import overleaf
    pid = '0123456789abcdef01234567'
    for text in (f'https://www.overleaf.com/project/{pid}', f'https://git.overleaf.com/{pid}', pid,
                 f'https://latex.uni.edu/project/{pid}?x=1'):
        assert overleaf.project_id_from_url(text) == pid
    with pytest.raises(overleaf.OverleafError):
        overleaf.project_id_from_url('https://www.overleaf.com/project')
    assert overleaf.git_url(pid, {}) == f'https://git.overleaf.com/{pid}'
    assert overleaf.git_url(pid, {'overleaf_server': 'https://latex.uni.edu/'}) == f'https://latex.uni.edu/git/{pid}'
    assert overleaf.project_page(pid, {}) == f'https://www.overleaf.com/project/{pid}'


@pytest.mark.skipif(shutil.which('git') is None, reason='git not installed')
def test_overleaf_upload_clone_push_pull_with_a_local_git_server(home, tmp_path):
    from spm_studio.documents import overleaf
    pid = 'abcdefabcdefabcdefabcdef'
    server = tmp_path / 'server'
    server.mkdir()
    bare = server / pid
    subprocess.run(['git', 'init', '--bare', '-q', '-b', 'master', str(bare)], check=True)
    seed = tmp_path / 'seed'
    subprocess.run(['git', 'clone', '-q', str(bare), str(seed)], check=True, capture_output=True)
    (seed / 'main.tex').write_text('\\documentclass{article}\\begin{document}x\\end{document}\n')
    (seed / 'figures').mkdir()
    (seed / 'figures' / '.keep').write_text('')
    for args in (['add', '-A'], ['-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'init'],
                 ['push', '-q', 'origin', 'HEAD:master']):
        subprocess.run(['git', *args], cwd=seed, check=True, capture_output=True)
    conf = {'overleaf_git_url': server.as_uri()}
    client = overleaf.OverleafClient(conf, token='secret-token', cache=tmp_path / 'cache')
    assert client.test(pid) == 'Connected'
    assert 'figures' in client.folders(pid)
    figure = tmp_path / 'scan.pdf'
    figure.write_bytes(b'%PDF')
    assert client.upload(pid, [figure], 'figures/new') == ['figures/new/scan.pdf']
    log = subprocess.run(['git', '--git-dir', str(bare), 'log', '--name-only', '--format=%s'], capture_output=True,
                         text=True).stdout
    assert 'figures/new/scan.pdf' in log
    # editor working copy: clone, edit, push; edit on "Overleaf", pull
    work = tmp_path / 'work'
    client.clone_project(pid, work)
    assert overleaf.OverleafClient.linked_project(work) == pid
    assert 'secret-token' not in (work / '.git' / 'config').read_text()
    (work / 'main.tex').write_text('changed\n')
    (work / '.spm_build').mkdir()
    (work / '.spm_build' / 'main.log').write_text('ignored')
    assert client.push_project(work) == 'Pushed to Overleaf'
    files = subprocess.run(['git', '--git-dir', str(bare), 'ls-tree', '-r', '--name-only', 'master'],
                           capture_output=True, text=True).stdout
    assert 'main.tex' in files and '.spm_build' not in files
    subprocess.run(['git', 'pull', '-q', 'origin', 'master'], cwd=seed, check=True, capture_output=True)
    (seed / 'refs.bib').write_text('@misc{a,title={A}}\n')
    for args in (['add', '-A'], ['-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'bib'],
                 ['push', '-q', 'origin', 'HEAD:master']):
        subprocess.run(['git', *args], cwd=seed, check=True, capture_output=True)
    client.pull_project(work)
    assert (work / 'refs.bib').is_file()
    with pytest.raises(overleaf.OverleafError):
        client.upload(pid, [figure], '../outside')


# ============================================================================ GUI part
@pytest.fixture
def qt(home, monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    monkeypatch.setenv('SPM_STUDIO_NO_UPDATE_CHECK', '1')
    app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(home / 'config'))
    return app


@pytest.fixture
def window(qt, home):
    from spm_studio.ui.main_window import MainWindow
    win = MainWindow()
    win.show()
    qt.processEvents()
    yield win
    win.documents.close_all()
    win.close()
    qt.processEvents()


def _wait(app, condition, ms=15000):
    import time
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return condition()


def test_no_editor_buttons_and_the_settings_page(window, qt):
    # 0.0.36: the LaTeX and presentation editors are Mona's pages: no buttons, whatever the settings say
    from spm_studio.documents import settings
    from spm_studio.ui.settings_dialog import SettingsDialog, PAGES
    settings.update(latex_enabled=True, slides_enabled=True)
    window.refresh_document_buttons()
    assert not window.latex_button.isVisibleTo(window) and not window.slides_button.isVisibleTo(window)
    assert ('documents', 'Documents', 'latex') in PAGES
    dialog = SettingsDialog(window, 'documents')
    dialog.show()
    qt.processEvents()
    from PySide6.QtWidgets import QPushButton
    assert any(b.text() == 'Open Mona' for b in dialog.findChildren(QPushButton))
    dialog.show_page('library')
    for kind in ('latex_templates', 'slide_templates'):
        dialog.kind_combo.setCurrentIndex(dialog.kind_combo.findData(kind))
        qt.processEvents()
        assert dialog.items.count() >= 4 and dialog.lib_new_template.isVisible()
    dialog.close()


MISSING_LOG = r"""
(./main.tex
./main.tex:3: LaTeX Error: File `fancytables.sty' not found.

Type X to quit or <RETURN> to proceed,
! LaTeX Error: File `tikzlibrarycalc2.code.tex' not found.
! LaTeX Error: File `sections/intro.tex' not found.
! Package babel Error: Unknown option 'french'. Either you misspelled it
LaTeX Warning: You have requested, on input line 7, version
`2099/01/01' of package siunitx,
but only version
`2024-01-25 v3.3.10' is available.
I couldn't open style file achemso.bst
"""


def test_missing_and_outdated_packages_are_found_in_the_log():
    from spm_studio.documents import tex_packages
    needs = tex_packages.needs(MISSING_LOG)
    found = {(n.kind, n.package, n.file) for n in needs}
    assert ('missing', 'fancytables', 'fancytables.sty') in found
    assert ('missing', 'pgf', 'tikzlibrarycalc2.code.tex') in found
    assert ('missing', 'babel-french', '') in found
    assert ('missing', 'achemso', 'achemso.bst') in found
    assert ('outdated', 'siunitx', '') in found
    assert not any('intro' in n.package for n in needs)          # a project file is not a package
    assert needs[0].label() == 'Install fancytables'
    assert [n.label() for n in needs if n.kind == 'outdated'] == ['Update siunitx']
    assert tex_packages.package_for_file('tikz.sty') == 'pgf' and tex_packages.package_for_file('foo.cls') == 'foo'
    assert tex_packages.package_name_valid('revtex4-2') and not tex_packages.package_name_valid('a; rm -rf /')
    assert tex_packages.needs('') == []


@pytest.mark.skipif(os.name == 'nt', reason='shell-script fakes')
@pytest.mark.parametrize('debian', [False, True])
def test_package_installation_commands(tmp_path, monkeypatch, debian):
    from spm_studio.documents import tex, tex_packages
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    calls = tmp_path / 'calls.txt'
    installed = tmp_path / 'installed.txt'
    (bin_dir / 'tlmgr').write_text(
        '#!/bin/sh\necho "$@" >> %s\n'
        'case "$*" in *"--version"*) echo "TeX Live (https://tug.org/texlive) version 2023";;\n'
        '*"search"*) printf "fancytables:\\n\\ttexmf-dist/tex/latex/fancytables/fancytables.sty\\n";;\n'
        '*"install"*) echo fancytables.sty >> %s;;\nesac\nexit 0\n' % (calls, installed))
    (bin_dir / 'kpsewhich').write_text('#!/bin/sh\ngrep -qx "$1" %s 2>/dev/null && echo /x/$1\nexit 0\n' % installed)
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    monkeypatch.setenv('PATH', str(bin_dir) + os.pathsep + os.environ.get('PATH', ''))
    monkeypatch.setattr(tex_packages, '_is_debian_texlive', lambda: debian)
    monkeypatch.setattr(tex_packages, 'manager', lambda: 'tlmgr')
    assert not tex_packages.is_installed('fancytables.sty')
    log = []
    need = tex_packages.Need('missing', 'fancytables.sty', 'fancytables')
    ok, message = tex_packages.install([need], log=log.append)
    assert ok, (message, log)
    assert tex_packages.is_installed('fancytables.sty') and message == 'Installed fancytables'
    lines = calls.read_text().splitlines()
    assert any('search --global --file /fancytables.sty' in line for line in lines)
    install_line = next(line for line in lines if 'install fancytables' in line)
    assert ('--usermode' in install_line) == debian
    if debian:
        assert 'init-usertree' in lines[0]
    assert 'tlmgr' in tex_packages.manual_command(['x'])
    ok, message = tex_packages.install(['bad name;'], log=log.append)
    assert not ok
