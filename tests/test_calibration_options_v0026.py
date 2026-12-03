"""Host controls must work, not merely appear as unsupported manifest metadata."""
import json
import pytest
from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication,QPushButton,QListWidget,QDialog
from spm_studio.core.registry import load_manifest
from spm_studio.ui.module_panel import ModulePanel
from spm_studio.shared.ui_strings import set_combo_key
from spm_studio.ui.recap_dialog import RecapFolderDialog

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])

def test_calibration_collapsed_and_picker(qapp, tmp_path):
    panel=ModulePanel()
    paths=[str(tmp_path/f'{i}.sxm') for i in range(3)]
    panel.project_paths_provider=lambda:paths
    panel.set_module(load_manifest(ROOT/'scripts/microscope_calibration/module.json'),['Z','Frequency_Shift_2'],'Frequency_Shift_2')
    panel.show()
    QApplication.processEvents()
    advanced=panel.findChild(QPushButton,'ModuleAdvancedSettings')
    picker=panel.findChild(QPushButton,'ProjectScanPicker')
    assert advanced and not advanced.isChecked()
    assert not panel.widgets['scan_colormap'].isVisible()
    assert not picker.isVisible()
    advanced.click()
    assert panel.widgets['scan_colormap'].isVisible()
    advanced.click()
    assert not panel.widgets['scan_colormap'].isVisible()
    set_combo_key(panel.widgets['scan_scope'],'Multiple scans')
    assert panel.widgets['multiple_scan_scope'].isVisible()
    set_combo_key(panel.widgets['multiple_scan_scope'],'Choose scans')
    assert picker.isVisible()
    def choose():
        dlg=QApplication.activeModalWidget()
        if isinstance(dlg,QDialog):
            listing=dlg.findChild(QListWidget,'ProjectScanChecklist')
            if listing and listing.count()==3:
                listing.item(1).setCheckState(Qt.CheckState.Checked)
                dlg.accept()
                return
            dlg.reject()
    QTimer.singleShot(50,choose)
    picker.click()
    assert json.loads(panel.values()['selected_scan_paths'])==[paths[1]]
    set_combo_key(panel.widgets['calibration_mode'],'Check calibration')
    assert panel.run_button.text()=='Check calibration'
    assert panel.widgets['verification_tolerance_percent'].isVisible()
    assert not panel.widgets['xy_method'].isVisible()
    assert float(panel.values()['verification_tolerance_percent'])==3
    panel.close()

def test_recap_destination_modes(qapp,tmp_path):
    source=tmp_path/'source';source.mkdir()
    existing=tmp_path/'existing';existing.mkdir()
    d=RecapFolderDialog(tmp_path/'new',3,current_folder=source,selected_count=1,total_count=3,last_destination=str(existing))
    d.mode.setCurrentIndex(1)
    assert d.folder()==source
    d.mode.setCurrentIndex(2)
    assert d.folder()==existing
    d.scope.setCurrentIndex(1)
    assert d.copy_selected_only()
    d.close()
