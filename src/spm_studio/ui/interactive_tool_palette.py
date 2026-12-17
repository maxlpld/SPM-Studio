"""Gwyddion-inspired native interactive tool palette + live numerical previews.

No Qt tool pretends to be a direct plug-in to the external Gwyddion program.
"""
from __future__ import annotations
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,
    QPushButton,QToolButton,QButtonGroup,QPlainTextEdit,QDoubleSpinBox,QFormLayout,QGroupBox,QSizePolicy)
from .live_analysis import LivePlot
from ..core.interactive_tools import TOOLS, TOOL_BY_ID


ACTIONS = {
    'three_point':'Apply 3-point level',
    'path_level':'Apply path level',
    'crop':'Crop selected region',
    'mask':'Add rectangle to mask',
    'grain_remove':'Remove mask grain',
    'spot_remove':'Repair selected spot',
    'color_range':'Apply selected contrast',
    'filter':'Apply Gaussian filter',
}


# v0.0.42: tools of the image toolbar now live here too (Hand, Region, Profiles, Molecules)
EXTRA_TOOLS = {
    'hand': ('Hand', 'hand', 'Move lines and regions: drag one, or drag a box around several, then drag them.\n'
             'Ctrl+C / Ctrl+V copy and paste them, also onto another channel.'),
    'region': ('Region', 'rect', 'Draw a rectangular region (for Crop and the analysis tools).'),
    'molecules': ('Molecules', 'molecule', 'Place molecules by hand at true scale.'),
}
# Short names under the icons
CAPTIONS = {
    'navigate': 'Move', 'read_value': 'Value', 'distance': 'Distance', 'profile': 'Profiles', 'radial': 'Radial',
    'channel_values': 'Channels', 'statistics': 'Statistics', 'distribution': 'Histogram', 'row_stats': 'Rows',
    'correlation': 'Correlation', 'roughness': 'Roughness', 'three_point': '3-point level', 'path_level': 'Path level',
    'crop': 'Crop', 'mask': 'Mask', 'grain_measure': 'Grains', 'grain_remove': 'Remove grain',
    'spot_remove': 'Spot repair', 'color_range': 'Contrast', 'filter': 'Filter', 'selection_manager': 'Selections',
    'fft': 'FFT', 'hand': 'Hand', 'region': 'Region', 'molecules': 'Molecules',
}
ORDER = ('navigate', 'hand', 'region', 'profile', 'molecules', 'read_value', 'distance', 'radial', 'channel_values',
         'statistics', 'distribution', 'row_stats', 'correlation', 'roughness', 'fft', 'three_point', 'path_level',
         'crop', 'mask', 'grain_measure', 'grain_remove', 'spot_remove', 'color_range', 'filter', 'selection_manager')
# Tools whose settings open in this panel, in place of the measurements
PANEL_TOOLS = ('profile', 'molecules')


class InteractiveToolPalette(QWidget):
    toolSelected=Signal(str)
    actionRequested=Signal(str)

    def __init__(self,parent=None):
        super().__init__(parent)
        self._id='navigate'
        self._ready=False
        layout=QVBoxLayout(self); layout.setContentsMargins(10,10,10,10);layout.setSpacing(8)
        # v0.8: no instruction paragraphs; each pictogram explains itself on hover.
        tool_box=QGroupBox('Tools')
        tool_box.setToolTip('Choose a tool, then click or drag on the scan; results update live.')
        grid=QGridLayout(tool_box);grid.setContentsMargins(8,8,8,8);grid.setSpacing(4)
        self.buttons={}
        self.group=QButtonGroup(self);self.group.setExclusive(True)
        # v0.0.42: a drawn icon of what each tool does, its short name under it
        from spm_studio.shared.appearance import set_icon
        from spm_studio.shared.tool_icons import tool_icon_name
        for i,identifier in enumerate(ORDER):
            if identifier in EXTRA_TOOLS:
                label,icon_name,instructions=EXTRA_TOOLS[identifier]
            elif identifier in TOOL_BY_ID:
                tool=TOOL_BY_ID[identifier];label,instructions=tool.label,tool.instructions
                icon_name=tool_icon_name(identifier)
            else:
                continue
            if identifier=='molecules':icon_name='molecule'
            btn=QToolButton()
            btn.setObjectName(f'ImageTool_{identifier}')
            btn.setText(CAPTIONS.get(identifier,label))
            set_icon(btn,icon_name)
            btn.setIconSize(QSize(22,22))
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            btn.setProperty('toolTile',True)
            btn.setCheckable(True)
            btn.setMinimumSize(64,56)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
            f=btn.font();f.setPointSizeF(max(7.,f.pointSizeF()*0.82));btn.setFont(f)
            btn.setToolTip(f'{label}\n{instructions}')
            btn.setAccessibleName(label)
            grid.addWidget(btn,len(self.buttons)//4,len(self.buttons)%4)
            self.group.addButton(btn)
            btn.clicked.connect(lambda checked=False, name=identifier:self.select(name))
            self.buttons[identifier]=btn
        for column in range(4):grid.setColumnStretch(column,1)
        self.buttons['navigate'].setChecked(True)
        layout.addWidget(tool_box)
        self.heading=QLabel('Navigate / move')
        self.heading.setObjectName('heading')
        layout.addWidget(self.heading)
        self.help=QLabel(TOOL_BY_ID[self._id].instructions);self.help.setWordWrap(True)
        self.help.setObjectName('hint')
        layout.addWidget(self.help)
        self.results=QPlainTextEdit()
        self.results.setReadOnly(True)
        self.results.setMinimumHeight(110)
        self.results.setMaximumHeight(145)
        self.results.setPlaceholderText('Measurements appear here')
        layout.addWidget(self.results)
        self.plot=LivePlot()
        self.plot.setMinimumHeight(190)
        self.plot.setMaximumHeight(190)
        self.plot.setVisible(False)
        layout.addWidget(self.plot)
        # v0.0.42: Profiles and Molecules show their whole settings here
        self.panels={}
        self.panel_host=QVBoxLayout();self.panel_host.setContentsMargins(0,0,0,0)
        layout.addLayout(self.panel_host)
        options=QFormLayout()
        self.filter_sigma=QDoubleSpinBox()
        self.filter_sigma.setRange(0.1,40.0)
        self.filter_sigma.setDecimals(2)
        self.filter_sigma.setSingleStep(0.25)
        self.filter_sigma.setValue(1.0)
        self.filter_sigma.setSuffix(' px')
        self.filter_sigma.valueChanged.connect(lambda *_:self.actionRequested.emit('preview'))
        self.filter_sigma_label=QLabel('Gaussian σ')
        options.addRow(self.filter_sigma_label,self.filter_sigma)
        layout.addLayout(options)
        self.apply=QPushButton('Apply')
        self.apply.setProperty('primary',True)
        self.apply.clicked.connect(lambda:self.actionRequested.emit('apply'))
        layout.addWidget(self.apply)
        self.crop_others=QPushButton('Crop all channels')
        self.crop_others.setToolTip('Crop other acquisition channels at the same physical position. Future channels inherit the crop automatically.')
        self.crop_others.clicked.connect(lambda:self.actionRequested.emit('crop_all'))
        layout.addWidget(self.crop_others)
        self.crop_reset=QPushButton('Reset crop')
        self.crop_reset.clicked.connect(lambda:self.actionRequested.emit('crop_reset'))
        layout.addWidget(self.crop_reset)
        self._crop_active=False
        more=QHBoxLayout()
        for label,key in [('Subtract mask','subtract_mask'),('Invert','invert_mask'),('Clear mask','clear_mask')]:
            b=QPushButton(label)
            b.clicked.connect(lambda checked=False, action=key:self.actionRequested.emit(action))
            more.addWidget(b)
            setattr(self,key,b)
        layout.addLayout(more)
        self.clear_selection=QPushButton('Clear selection')
        self.clear_selection.clicked.connect(lambda:self.actionRequested.emit('clear_selection'))
        layout.addWidget(self.clear_selection)
        layout.addStretch(1)
        self._refresh_controls()

    @property
    def current(self):
        return self._id

    def label_of(self, identifier):
        if identifier in EXTRA_TOOLS:
            return EXTRA_TOOLS[identifier][0]
        return TOOL_BY_ID[identifier].label

    def set_panel(self, identifier, widget):
        """The settings shown here while ``identifier`` is the chosen tool (Profiles, Molecules)."""
        old=self.panels.get(identifier)
        if old is widget:
            return
        if old is not None:
            old.hide();self.panel_host.removeWidget(old)
        self.panels[identifier]=widget
        self.panel_host.addWidget(widget)
        widget.setVisible(self._id==identifier)
        self._refresh_controls()

    def select(self, identifier):
        if identifier not in TOOL_BY_ID and identifier not in EXTRA_TOOLS:raise ValueError('Unknown interactive tool')
        self._id=identifier
        if identifier in self.buttons:self.buttons[identifier].setChecked(True)
        if identifier in EXTRA_TOOLS:
            self.heading.setText(EXTRA_TOOLS[identifier][0])
            self.help.setText(EXTRA_TOOLS[identifier][2])
        else:
            tool=TOOL_BY_ID[identifier]
            self.heading.setText(tool.label)
            self.help.setText(tool.instructions)
        self.results.setPlainText('')
        self.plot.setVisible(False)
        self._ready=False
        self._refresh_controls()
        self.toolSelected.emit(identifier)

    def set_crop_active(self, active: bool):
        self._crop_active=bool(active)
        self._refresh_controls()

    def _refresh_controls(self):
        panel=self._id in PANEL_TOOLS
        for identifier,widget in self.panels.items():
            widget.setVisible(identifier==self._id)
        self.results.setVisible(not panel and self._id not in ('hand','region'))
        self.help.setVisible(not panel)
        if panel:self.plot.setVisible(False)
        self.filter_sigma.setVisible(self._id=='filter')
        self.filter_sigma_label.setVisible(self._id=='filter')
        self.apply.setVisible(self._id in ACTIONS)
        self.apply.setText(ACTIONS.get(self._id,'Apply'))
        self.apply.setEnabled(self._ready)
        # Crop all / Reset crop live once, in the image toolbar's Crop menu (v0.8).
        self.crop_others.setVisible(False)
        self.crop_others.setEnabled(self._crop_active)
        self.crop_reset.setVisible(False)
        self.crop_reset.setEnabled(self._crop_active)
        for key in ('subtract_mask','invert_mask','clear_mask'):
            getattr(self,key).setVisible(self._id in ('mask','grain_remove','grain_measure'))

    def show_results(self, result, *, ready=False):
        if self._id in PANEL_TOOLS or self._id in ('hand','region'):
            return                                  # their own settings are shown instead
        self._ready=bool(ready)
        self.apply.setEnabled(self._ready)
        self.results.setPlainText('\n'.join(result.get('lines',[])))
        series=result.get('series',[])
        self.plot.setVisible(bool(series))
        if series:
            # The existing lightweight chart is read-only here: the Gwyddion
            # selection itself is edited directly on the image preview.
            self.plot.profiles(series)
            self.plot.title=self.heading.text()+' · live preview'
