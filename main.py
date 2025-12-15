"""
Desktop GUI Application for Shorts Factory.
Main window with tabs for shorts creation, channel management, and settings.
"""
import sys
import os
import json
import warnings
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import shutil
import subprocess
from threading import Thread
from PySide6.QtCore import QTimer
import asyncio

# Suppress Vertex AI SDK Deprecation Warning (Removal scheduled for June 2026)
# This keeps the console clean for the user.
warnings.filterwarnings("ignore", category=UserWarning, module="vertexai.generative_models")

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QLabel, QLineEdit, QPushButton, QComboBox, QTextEdit,
    QGroupBox, QFormLayout, QProgressBar, QMessageBox, QFileDialog,
    QListWidget, QListWidgetItem, QDialog, QDialogButtonBox, QCheckBox,
    QDateTimeEdit, QDateEdit, QTimeEdit, QGridLayout, QSpinBox, QColorDialog,
    QDoubleSpinBox, QScrollArea, QFrame
)
from PySide6.QtCore import Qt, Signal, QObject, QDateTime, QDate, QTime
from PySide6.QtGui import QFont, QFontDatabase, QColor

from config import config
from script_engine import script_engine
from audio_engine import audio_engine
from composer_engine import composer_engine
from youtube_uploader import youtube_uploader
from trend_hunter import trend_hunter
from media_factory import MediaFactory
from effect_processor import EffectProcessor
from license_manager import license_manager


# Project root
PROJECT_ROOT = Path(__file__).parent
ENV_FILE = PROJECT_ROOT / '.env'
CHANNELS_FILE = PROJECT_ROOT / 'channels.json'


class WorkerSignals(QObject):
    """Signals for worker thread."""
    progress = Signal(str)
    finished = Signal(str)
    error = Signal(str)
    upload_finished = Signal(str)  # New signal for upload completion
    topic_generated = Signal(dict) # New signal for topic generation results


class StreamRedirector(QObject):
    """Redirects stdout/stderr to a signal."""
    text_written = Signal(str)
    
    def write(self, text):
        self.text_written.emit(str(text))
        
    def flush(self):
        pass


_cached_fonts = None

def get_system_fonts():
    """Get list of available system fonts (Family Name, Path)."""
    global _cached_fonts
    if _cached_fonts is not None:
        return _cached_fonts
        
    fonts = []
    font_dirs = [Path("C:/Windows/Fonts"), Path(os.path.expanduser("~/.local/share/fonts"))]
    
    db = QFontDatabase()
    
    for font_dir in font_dirs:
        if font_dir.exists():
            for ext in ['*.ttf', '*.otf']:
                for font_path in font_dir.glob(ext):
                    try:
                        # Load font to get family name
                        font_id = db.addApplicationFont(str(font_path))
                        if font_id != -1:
                            families = db.applicationFontFamilies(font_id)
                            if families:
                                name = families[0]
                                fonts.append((name, font_path))
                    except:
                        continue
    
    # Sort by name
    _cached_fonts = sorted(fonts, key=lambda x: x[0])
    return _cached_fonts

class ColorButton(QPushButton):
    """Button to select color."""
    colorChanged = Signal(str)

    def __init__(self, color="#FFFFFF", parent=None):
        super().__init__(parent)
        self.setFixedSize(50, 25)
        self.setCursor(Qt.PointingHandCursor)
        self._color = color
        self.update_style()
        self.clicked.connect(self.pick_color)

    def pick_color(self):
        color = QColorDialog.getColor(QColor(self._color), self)
        if color.isValid():
            self._color = color.name()
            self.update_style()
            self.colorChanged.emit(self._color)

    def update_style(self):
        # Determine text color based on background brightness
        c = QColor(self._color)
        text_color = "black" if (c.red()*0.299 + c.green()*0.587 + c.blue()*0.114) > 128 else "white"
        self.setStyleSheet(f"background-color: {self._color}; border: 1px solid #888; border-radius: 4px; color: {text_color};")
        self.setText(self._color)

    def color(self):
        return self._color

    def setColor(self, color):
        self._color = color
        self.update_style()


class UploadDialog(QDialog):
    """Dialog for video upload settings."""
    
    def __init__(self, parent=None, title="", description="", privacy_index=0, is_scheduled=False, schedule_dt=None):
        super().__init__(parent)
        self.setWindowTitle("유튜브 업로드 설정")
        self.setMinimumWidth(500)
        self.setMinimumHeight(400)
        
        layout = QVBoxLayout(self)
        
        # Form
        form_layout = QFormLayout()
        
        self.title_input = QLineEdit(title)
        form_layout.addRow("제목:", self.title_input)
        
        self.desc_input = QTextEdit()
        self.desc_input.setPlainText(description)
        self.desc_input.setMaximumHeight(150)
        form_layout.addRow("설명:", self.desc_input)
        
        self.privacy_combo = QComboBox()
        self.privacy_combo.addItems(["비공개 (Private)", "공개 (Public)", "일부 공개 (Unlisted)"])
        self.privacy_combo.setCurrentIndex(privacy_index)
        form_layout.addRow("공개 상태:", self.privacy_combo)
        
        layout.addLayout(form_layout)
        
        # Schedule Group
        schedule_group = QGroupBox("예약 업로드")
        schedule_layout = QVBoxLayout()
        
        self.schedule_chk = QCheckBox("나중에 게시 (예약)")
        self.schedule_chk.setChecked(is_scheduled)
        self.schedule_chk.stateChanged.connect(self.toggle_schedule)
        schedule_layout.addWidget(self.schedule_chk)
        
        # Date/Time Layout
        dt_layout = QHBoxLayout()
        
        # Date Picker
        self.date_input = QDateEdit()
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        dt_layout.addWidget(self.date_input)
        
        # Time Picker (ComboBox)
        self.time_input = QComboBox()
        # Generate 15-min intervals
        for h in range(24):
            for m in range(0, 60, 15):
                self.time_input.addItem(f"{h:02d}:{m:02d}")
        dt_layout.addWidget(self.time_input)
        
        schedule_layout.addLayout(dt_layout)
        
        # Set Initial Values
        if schedule_dt:
            self.date_input.setDate(schedule_dt.date())
            # Find closest time slot
            target_time = schedule_dt.time()
            target_minutes = target_time.hour() * 60 + target_time.minute()
            
            closest_idx = 0
            min_diff = 24 * 60
            
            for i in range(self.time_input.count()):
                time_str = self.time_input.itemText(i)
                h, m = map(int, time_str.split(':'))
                minutes = h * 60 + m
                diff = abs(minutes - target_minutes)
                if diff < min_diff:
                    min_diff = diff
                    closest_idx = i
            self.time_input.setCurrentIndex(closest_idx)
        else:
            # Default: Tomorrow same time or next hour? Let's say +1 hour
            next_hour = QDateTime.currentDateTime().addSecs(3600)
            self.date_input.setDate(next_hour.date())
            # Set time to next hour :00
            h = next_hour.time().hour()
            time_str = f"{h:02d}:00"
            idx = self.time_input.findText(time_str)
            if idx >= 0:
                self.time_input.setCurrentIndex(idx)
        
        schedule_group.setLayout(schedule_layout)
        layout.addWidget(schedule_group)
        
        # Buttons
        button_box = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)
        
        self.toggle_schedule() # Init state

    def toggle_schedule(self):
        is_scheduled = self.schedule_chk.isChecked()
        self.date_input.setEnabled(is_scheduled)
        self.time_input.setEnabled(is_scheduled)

    def get_data(self):
        # Construct QDateTime
        date = self.date_input.date()
        time_str = self.time_input.currentText()
        h, m = map(int, time_str.split(':'))
        time = QTime(h, m)
        dt = QDateTime(date, time)
        
        return {
            'title': self.title_input.text().strip(),
            'description': self.desc_input.toPlainText().strip(),
            'privacy_index': self.privacy_combo.currentIndex(),
            'is_scheduled': self.schedule_chk.isChecked(),
            'schedule_dt': dt
        }


class ChannelDialog(QDialog):
    """Dialog for adding/editing a channel."""
    
    def __init__(self, parent=None, channel_data=None):
        super().__init__(parent)
        self.setWindowTitle("채널 설정")
        self.setMinimumWidth(500)
        self.setMinimumHeight(600)
        
        layout = QVBoxLayout(self)
        
        # Tabs
        tabs = QTabWidget()
        layout.addWidget(tabs)
        
        # --- Tab 1: Basic Settings ---
        basic_tab = QWidget()
        basic_layout = QVBoxLayout(basic_tab)
        form_layout = QFormLayout()
        
        self.channel_id_input = QLineEdit()
        form_layout.addRow("채널 ID (고유값):", self.channel_id_input)
        
        self.persona_input = QLineEdit()
        form_layout.addRow("페르소나:", self.persona_input)
        
        self.tone_input = QLineEdit()
        form_layout.addRow("말투/톤:", self.tone_input)
        
        self.audience_input = QLineEdit()
        form_layout.addRow("타겟 청중:", self.audience_input)
        
        self.description_input = QTextEdit()
        self.description_input.setPlaceholderText("채널 설명을 입력하세요...")
        self.description_input.setMaximumHeight(100)
        form_layout.addRow("채널 설명:", self.description_input)
        
        self.image_conditions_input = QTextEdit()
        self.image_conditions_input.setPlaceholderText("이미지 생성 시 반영할 조건 (예: 사이버펑크 스타일, 몽환적인 분위기, 인물 제외)")
        self.image_conditions_input.setMaximumHeight(80)
        form_layout.addRow("이미지 생성 조건:", self.image_conditions_input)
        
        basic_layout.addLayout(form_layout)
        tabs.addTab(basic_tab, "기본 설정")
        
        # --- Tab 2: Style Settings ---
        style_tab = QWidget()
        style_layout = QVBoxLayout(style_tab)
        
        # Helper to create font selector
        def create_font_selector(current_font=None):
            combo = QComboBox()
            try:
                system_fonts = get_system_fonts()
                combo.addItem("기본 (Malgun Gothic)", "")
                for name, path in system_fonts:
                    combo.addItem(name, str(path))
                    combo.setItemData(combo.count()-1, f"<html><head/><body><p style='font-family:{name}; font-size:16pt;'>{name} 123 가나다</p></body></html>", Qt.ToolTipRole)
            except Exception as e:
                print(f"Error loading fonts: {e}")
                combo.addItem("기본 (Malgun Gothic)", "")
            
            if current_font:
                # Try to set current font
                index = combo.findData(current_font)
                if index == -1:
                    # Try normalized match
                    import os
                    norm_saved = os.path.normpath(current_font).lower()
                    for i in range(combo.count()):
                        item_data = combo.itemData(i)
                        if item_data:
                            norm_item = os.path.normpath(item_data).lower()
                            if norm_saved == norm_item:
                                index = i
                                break
                if index >= 0:
                    combo.setCurrentIndex(index)
            
            return combo

        # Title Style
        title_group = QGroupBox("제목 스타일")
        title_layout = QGridLayout()
        
        title_layout.addWidget(QLabel("폰트:"), 0, 0)
        self.title_font_combo = create_font_selector(channel_data.get('title_font') if channel_data else channel_data.get('font') if channel_data else None)
        title_layout.addWidget(self.title_font_combo, 0, 1, 1, 3)
        
        title_font_btn = QPushButton("찾아보기...")
        title_font_btn.clicked.connect(lambda: self.browse_font(self.title_font_combo))
        title_layout.addWidget(title_font_btn, 0, 4, 1, 2)
        
        title_layout.addWidget(QLabel("크기:"), 1, 0)
        self.title_size_spin = QSpinBox()
        self.title_size_spin.setRange(20, 200)
        self.title_size_spin.setValue(80)
        title_layout.addWidget(self.title_size_spin, 1, 1)
        
        title_layout.addWidget(QLabel("글자색:"), 1, 2)
        self.title_color_btn = ColorButton("#FFFFFF")
        title_layout.addWidget(self.title_color_btn, 1, 3)
        
        title_layout.addWidget(QLabel("테두리색:"), 1, 4)
        self.title_border_btn = ColorButton("#000000")
        title_layout.addWidget(self.title_border_btn, 1, 5)
        
        title_layout.addWidget(QLabel("자간:"), 2, 0)
        self.title_letter_spacing = QSpinBox()
        self.title_letter_spacing.setRange(-20, 100)
        self.title_letter_spacing.setValue(0)
        title_layout.addWidget(self.title_letter_spacing, 2, 1)
        
        title_layout.addWidget(QLabel("줄간격:"), 2, 2)
        self.title_line_spacing = QDoubleSpinBox()
        self.title_line_spacing.setRange(0.5, 3.0)
        self.title_line_spacing.setSingleStep(0.1)
        self.title_line_spacing.setValue(1.2)
        title_layout.addWidget(self.title_line_spacing, 2, 3)
        
        self.title_bg_chk = QCheckBox("배경 사용")
        title_layout.addWidget(self.title_bg_chk, 3, 0, 1, 2)
        
        title_layout.addWidget(QLabel("배경색:"), 3, 2)
        self.title_bg_color_btn = ColorButton("#000000")
        title_layout.addWidget(self.title_bg_color_btn, 3, 3)
        
        title_layout.addWidget(QLabel("투명도:"), 3, 4)
        self.title_bg_opacity = QSpinBox()
        self.title_bg_opacity.setRange(0, 100)
        self.title_bg_opacity.setValue(50)
        self.title_bg_opacity.setSuffix("%")
        title_layout.addWidget(self.title_bg_opacity, 3, 5)
        
        title_group.setLayout(title_layout)
        style_layout.addWidget(title_group)
        
        # Subtitle Style
        sub_group = QGroupBox("자막 스타일")
        sub_layout = QGridLayout()
        
        sub_layout.addWidget(QLabel("폰트:"), 0, 0)
        self.sub_font_combo = create_font_selector(channel_data.get('subtitle_font') if channel_data else channel_data.get('font') if channel_data else None)
        sub_layout.addWidget(self.sub_font_combo, 0, 1, 1, 3)
        
        sub_font_btn = QPushButton("찾아보기...")
        sub_font_btn.clicked.connect(lambda: self.browse_font(self.sub_font_combo))
        sub_layout.addWidget(sub_font_btn, 0, 4, 1, 2)
        
        sub_layout.addWidget(QLabel("크기:"), 1, 0)
        self.sub_size_spin = QSpinBox()
        self.sub_size_spin.setRange(20, 150)
        self.sub_size_spin.setValue(60)
        sub_layout.addWidget(self.sub_size_spin, 1, 1)
        
        sub_layout.addWidget(QLabel("줄수:"), 1, 2)
        self.sub_lines_combo = QComboBox()
        self.sub_lines_combo.addItems(["1줄", "2줄", "3줄"])
        self.sub_lines_combo.setCurrentIndex(1) # Default 2 lines
        sub_layout.addWidget(self.sub_lines_combo, 1, 3)
        
        sub_layout.addWidget(QLabel("글자색:"), 2, 0)
        self.sub_color_btn = ColorButton("#FFFFFF")
        sub_layout.addWidget(self.sub_color_btn, 2, 1)
        
        sub_layout.addWidget(QLabel("테두리색:"), 2, 2)
        self.sub_border_btn = ColorButton("#000000")
        sub_layout.addWidget(self.sub_border_btn, 2, 3)
        
        sub_layout.addWidget(QLabel("자간:"), 3, 0)
        self.sub_letter_spacing = QSpinBox()
        self.sub_letter_spacing.setRange(-20, 100)
        self.sub_letter_spacing.setValue(0)
        sub_layout.addWidget(self.sub_letter_spacing, 3, 1)
        
        sub_layout.addWidget(QLabel("줄간격:"), 3, 2)
        self.sub_line_spacing = QDoubleSpinBox()
        self.sub_line_spacing.setRange(0.5, 3.0)
        self.sub_line_spacing.setSingleStep(0.1)
        self.sub_line_spacing.setValue(1.5)
        sub_layout.addWidget(self.sub_line_spacing, 3, 3)
        
        self.sub_bg_chk = QCheckBox("배경 사용")
        self.sub_bg_chk.setChecked(True)
        sub_layout.addWidget(self.sub_bg_chk, 4, 0, 1, 2)
        
        sub_layout.addWidget(QLabel("배경색:"), 4, 2)
        self.sub_bg_color_btn = ColorButton("#000000")
        sub_layout.addWidget(self.sub_bg_color_btn, 4, 3)
        
        sub_layout.addWidget(QLabel("투명도:"), 4, 4)
        self.sub_bg_opacity = QSpinBox()
        self.sub_bg_opacity.setRange(0, 100)
        self.sub_bg_opacity.setValue(70)
        self.sub_bg_opacity.setSuffix("%")
        sub_layout.addWidget(self.sub_bg_opacity, 4, 5)

        # New Effects: Shadow & Animation
        self.sub_shadow_chk = QCheckBox("그림자 (Shadow)")
        sub_layout.addWidget(self.sub_shadow_chk, 5, 0)
        
        self.sub_shadow_color_btn = ColorButton("#000000")
        sub_layout.addWidget(self.sub_shadow_color_btn, 5, 1)
        
        sub_layout.addWidget(QLabel("오프셋:"), 5, 2)
        self.sub_shadow_offset = QSpinBox()
        self.sub_shadow_offset.setRange(1, 20)
        self.sub_shadow_offset.setValue(3)
        sub_layout.addWidget(self.sub_shadow_offset, 5, 3)
        
        sub_layout.addWidget(QLabel("애니메이션:"), 5, 4)
        self.sub_anim_combo = QComboBox()
        self.sub_anim_combo.addItems(["없음 (None)", "팝업 (Pop-up)", "타이핑 (Typewriter)"])
        sub_layout.addWidget(self.sub_anim_combo, 5, 5)
        
        sub_group.setLayout(sub_layout)
        style_layout.addWidget(sub_group)
        
        style_layout.addStretch()
        
        style_layout.addStretch()
        tabs.addTab(style_tab, "스타일 설정")

        # --- Tab 3: Voice Settings ---
        voice_tab = QWidget()
        voice_layout = QVBoxLayout(voice_tab)
        
        voice_form = QFormLayout()
        
        self.voice_combo = QComboBox()
        # Populate voices
        # Add optimized Shorts presets first
        self.voice_combo.addItem("Shorts 최적화 - 남성 (MALE)", "MALE")
        self.voice_combo.addItem("Shorts 최적화 - 여성 (FEMALE)", "FEMALE")
        self.voice_combo.insertSeparator(2)
        
        try:
            voices = asyncio.run(audio_engine.get_available_voices())
            for v in voices:
                name = f"{v['ShortName']} ({v['Gender']})"
                self.voice_combo.addItem(name, v['ShortName'])
        except Exception as e:
            print(f"Error loading voices: {e}")
            self.voice_combo.addItem("ko-KR-Neural2-A (Default)", "ko-KR-Neural2-A")
            
        voice_form.addRow("TTS 음성:", self.voice_combo)
        
        self.speed_input = QLineEdit()
        self.speed_input.setPlaceholderText("예: +0% (기본값)")
        voice_form.addRow("음성 속도:", self.speed_input)
        
        # Pitch Removed (Not supported in GCP/Ignored)
        
        voice_layout.addLayout(voice_form)
        
        info_label = QLabel("※ 'Shorts 최적화' 음성 선택 시, 속도와 톤은 자동으로 최적값으로 고정됩니다.")
        info_label.setStyleSheet("color: gray; font-size: 11px;")
        voice_layout.addWidget(info_label)
        
        # Test Section
        test_group = QGroupBox("목소리 테스트")
        test_layout = QVBoxLayout()
        
        self.test_text = QLineEdit("안녕하세요, 목소리 테스트입니다.")
        test_layout.addWidget(self.test_text)
        
        test_btn = QPushButton("🔊 목소리 들어보기")
        test_btn.clicked.connect(self.test_voice)
        test_btn.setCursor(Qt.PointingHandCursor)
        test_layout.addWidget(test_btn)
        
        test_group.setLayout(test_layout)
        voice_layout.addWidget(test_group)
        
        voice_layout.addStretch()
        tabs.addTab(voice_tab, "음성 설정 & 테스트")

        # Connect signals
        self.voice_combo.currentIndexChanged.connect(self.on_voice_changed)
        
        # Init state
        self.on_voice_changed()

        # --- Tab 4: Trend Settings ---
        trend_tab = QWidget()
        trend_layout = QVBoxLayout(trend_tab)
        
        # Competitors List
        trend_layout.addWidget(QLabel("경쟁사 채널 ID 목록:"))
        self.trend_competitor_list = QListWidget()
        self.trend_competitor_list.setMaximumHeight(100)
        trend_layout.addWidget(self.trend_competitor_list)
        
        # Add/Remove Competitors
        comp_btn_layout = QHBoxLayout()
        self.trend_competitor_input = QLineEdit()
        self.trend_competitor_input.setPlaceholderText("추가할 경쟁사 채널 ID 입력")
        comp_btn_layout.addWidget(self.trend_competitor_input)
        
        add_comp_btn = QPushButton("추가")
        add_comp_btn.clicked.connect(self.add_competitor)
        comp_btn_layout.addWidget(add_comp_btn)
        
        del_comp_btn = QPushButton("선택 삭제")
        del_comp_btn.clicked.connect(self.remove_competitor)
        comp_btn_layout.addWidget(del_comp_btn)
        
        trend_layout.addLayout(comp_btn_layout)
        
        # Search Keyword Input
        kw_layout = QHBoxLayout()
        kw_layout.addWidget(QLabel("검색 키워드 (경쟁사 미지정 시):"))
        self.trend_keyword_input = QLineEdit()
        self.trend_keyword_input.setPlaceholderText("예: 역사, 미스터리 (비워두면 카테고리 사용)")
        kw_layout.addWidget(self.trend_keyword_input)
        trend_layout.addLayout(kw_layout)
        
        # Filters Group
        filter_group = QGroupBox("필터 조건")
        filter_layout = QGridLayout()
        
        filter_layout.addWidget(QLabel("최소 구독자 수:"), 0, 0)
        self.trend_min_subs = QSpinBox()
        self.trend_min_subs.setRange(0, 100000000)
        self.trend_min_subs.setSingleStep(1000)
        self.trend_min_subs.setGroupSeparatorShown(True)
        self.trend_min_subs.setSuffix("명")
        filter_layout.addWidget(self.trend_min_subs, 0, 1)
        
        filter_layout.addWidget(QLabel("최소 조회수:"), 0, 2)
        self.trend_min_views = QSpinBox()
        self.trend_min_views.setRange(0, 100000000)
        self.trend_min_views.setSingleStep(1000)
        self.trend_min_views.setGroupSeparatorShown(True)
        self.trend_min_views.setSuffix("회")
        filter_layout.addWidget(self.trend_min_views, 0, 3)
        
        filter_layout.addWidget(QLabel("최소 성과 점수:"), 1, 0)
        self.trend_min_score = QDoubleSpinBox()
        self.trend_min_score.setRange(0.1, 100.0)
        self.trend_min_score.setSingleStep(0.1)
        self.trend_min_score.setValue(2.0)
        filter_layout.addWidget(self.trend_min_score, 1, 1)
        
        filter_group.setLayout(filter_layout)
        trend_layout.addWidget(filter_group)
        
        trend_layout.addStretch()
        tabs.addTab(trend_tab, "트렌드 설정")


        
        # Buttons
        button_box = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)
        
        # Load Data if editing
        if channel_data:
            self.channel_id_input.setText(channel_data.get('channel_id', ''))
            self.channel_id_input.setReadOnly(True) # Cannot change ID
            self.persona_input.setText(channel_data.get('persona', ''))
            self.tone_input.setText(channel_data.get('tone', ''))
            self.audience_input.setText(channel_data.get('audience', ''))
            
            # Voice
            saved_voice = channel_data.get('voice', '')
            if saved_voice:
                index = self.voice_combo.findData(saved_voice)
                if index >= 0:
                    self.voice_combo.setCurrentIndex(index)
                else:
                    # If not found (maybe custom or old), add it
                    self.voice_combo.addItem(f"{saved_voice} (Saved)", saved_voice)
                    self.voice_combo.setCurrentIndex(self.voice_combo.count() - 1)
            
            self.speed_input.setText(channel_data.get('speed', '+0%'))
            # Pitch removed
            self.description_input.setPlainText(channel_data.get('description', ''))
            self.image_conditions_input.setPlainText(channel_data.get('image_prompt_conditions', ''))
            
            # Set font selection (Legacy support handled in create_font_selector)
            pass # Already handled in init
            
            # Title
            self.title_size_spin.setValue(channel_data.get('title_font_size', 80))
            self.title_color_btn.setColor(channel_data.get('title_color', '#FFFFFF'))
            self.title_border_btn.setColor(channel_data.get('title_border_color', '#000000'))
            self.title_letter_spacing.setValue(channel_data.get('title_letter_spacing', 0))
            self.title_line_spacing.setValue(channel_data.get('title_line_spacing', 1.2))
            self.title_bg_chk.setChecked(channel_data.get('title_bg_enabled', False))
            self.title_bg_color_btn.setColor(channel_data.get('title_bg_color', '#000000'))
            self.title_bg_opacity.setValue(channel_data.get('title_bg_opacity', 50))
            
            # Subtitle
            self.sub_size_spin.setValue(channel_data.get('subtitle_font_size', 60))
            self.sub_lines_combo.setCurrentIndex(channel_data.get('subtitle_lines', 2) - 1)
            self.sub_color_btn.setColor(channel_data.get('subtitle_color', '#FFFFFF'))
            self.sub_border_btn.setColor(channel_data.get('subtitle_border_color', '#000000'))
            self.sub_letter_spacing.setValue(channel_data.get('subtitle_letter_spacing', 0))
            self.sub_line_spacing.setValue(channel_data.get('subtitle_line_spacing', 1.5))
            self.sub_bg_chk.setChecked(channel_data.get('subtitle_bg_enabled', True))
            self.sub_bg_color_btn.setColor(channel_data.get('subtitle_bg_color', '#000000'))
            self.sub_bg_opacity.setValue(channel_data.get('subtitle_bg_opacity', 70))
            
            # New Subtitle Effects
            self.sub_shadow_chk.setChecked(channel_data.get('subtitle_shadow_enabled', False))
            self.sub_shadow_color_btn.setColor(channel_data.get('subtitle_shadow_color', '#000000'))
            self.sub_shadow_offset.setValue(channel_data.get('subtitle_shadow_offset', 3))
            
            anim_map = {"none": 0, "popup": 1, "typewriter": 2}
            self.sub_anim_combo.setCurrentIndex(anim_map.get(channel_data.get('subtitle_animation', 'none'), 0))

            
            # Load Trend Config
            self.load_trend_config(channel_data.get('channel_id'))

    def load_trend_config(self, channel_id):
        """Load trend configuration for the channel."""
        if not channel_id:
            return
            
        config_file = Path("channel_config.json")
        if not config_file.exists():
            return
            
        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            ch_config = data.get(channel_id, {})
            
            # Competitors
            self.trend_competitor_list.clear()
            for comp in ch_config.get('competitors', []):
                self.trend_competitor_list.addItem(comp)
                
            # Keyword
            self.trend_keyword_input.setText(ch_config.get('search_keyword', ''))
            
            # Filters
            self.trend_min_subs.setValue(ch_config.get('min_subscribers', 0))
            self.trend_min_views.setValue(ch_config.get('min_views', 0))
            self.trend_min_score.setValue(ch_config.get('min_score', 2.0))
            
        except Exception as e:
            print(f"Error loading trend config in dialog: {e}")

    def add_competitor(self):
        """Add competitor to list."""
        comp_id = self.trend_competitor_input.text().strip()
        if comp_id:
            self.trend_competitor_list.addItem(comp_id)
            self.trend_competitor_input.clear()

    def remove_competitor(self):
        """Remove selected competitor."""
        row = self.trend_competitor_list.currentRow()
        if row >= 0:
            self.trend_competitor_list.takeItem(row)

    def on_voice_changed(self):
        """Enable/Disable speed input based on voice selection."""
        current_data = self.voice_combo.currentData()
        is_optimized = current_data in ["MALE", "FEMALE"]
        
        self.speed_input.setEnabled(not is_optimized)
        if is_optimized:
            self.speed_input.setPlaceholderText("자동 설정됨 (변경 불가)")
        else:
            self.speed_input.setPlaceholderText("예: +0% (기본값)")

    def browse_font(self, combo_box):
        """Open file dialog to select font."""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "폰트 선택", "", "Font Files (*.ttf *.otf)"
        )
        if file_path:
            # Add to combo if not exists
            index = combo_box.findData(file_path)
            if index == -1:
                from pathlib import Path
                name = Path(file_path).stem
                combo_box.addItem(f"{name} (Custom)", file_path)
                index = combo_box.count() - 1
            
            combo_box.setCurrentIndex(index)

    def test_voice(self):
        """Test the selected voice."""
        try:
            voice = self.voice_combo.currentData()
            text = self.test_text.text().strip()
            speed = self.speed_input.text().strip() or "+0%"
            
            if not text:
                return
                
            import tempfile
            import os
            
            temp_dir = Path(tempfile.gettempdir()) / "shorts_factory_test"
            temp_dir.mkdir(exist_ok=True)
            output_path = temp_dir / "test_voice.mp3"
            
            # Generate audio
            # Note: generate_audio is synchronous wrapper in AudioEngine? 
            # Let's check audio_engine.py. It has generate_audio which runs asyncio.run internally.
            # So we can call it directly.
            audio_engine.generate_audio(text, voice, output_path, rate=speed)
            
            # Play audio
            os.startfile(output_path)
            
        except Exception as e:
            QMessageBox.warning(self, "오류", f"목소리 테스트 실패: {e}")

    def get_channel_data(self):
        """Get channel data from form."""
        anim_map = {0: "none", 1: "popup", 2: "typewriter"}
        
        data = {
            'channel_id': self.channel_id_input.text().strip(),
            'persona': self.persona_input.text().strip(),
            'tone': self.tone_input.text().strip(),
            'voice': self.voice_combo.currentData(),
            'audience': self.audience_input.text().strip(),
            'speed': self.speed_input.text().strip() or '+0%',
            'description': self.description_input.toPlainText().strip(),
            'image_prompt_conditions': self.image_conditions_input.toPlainText().strip(),
            
            # Style Data
            'title_font': self.title_font_combo.currentData(),
            'title_font_size': self.title_size_spin.value(),
            'title_color': self.title_color_btn.color(),
            'title_border_color': self.title_border_btn.color(),
            'title_letter_spacing': self.title_letter_spacing.value(),
            'title_line_spacing': self.title_line_spacing.value(),
            'title_bg_enabled': self.title_bg_chk.isChecked(),
            'title_bg_color': self.title_bg_color_btn.color(),
            'title_bg_opacity': self.title_bg_opacity.value(),
            
            'subtitle_font': self.sub_font_combo.currentData(),
            'subtitle_font_size': self.sub_size_spin.value(),
            'subtitle_lines': self.sub_lines_combo.currentIndex() + 1,
            'subtitle_color': self.sub_color_btn.color(),
            'subtitle_border_color': self.sub_border_btn.color(),
            'subtitle_letter_spacing': self.sub_letter_spacing.value(),
            'subtitle_line_spacing': self.sub_line_spacing.value(),
            'subtitle_bg_enabled': self.sub_bg_chk.isChecked(),
            'subtitle_bg_color': self.sub_bg_color_btn.color(),
            'subtitle_bg_opacity': self.sub_bg_opacity.value(),
            
            # New Effects
            'subtitle_shadow_enabled': self.sub_shadow_chk.isChecked(),
            'subtitle_shadow_color': self.sub_shadow_color_btn.color(),
            'subtitle_shadow_offset': self.sub_shadow_offset.value(),
            'subtitle_animation': anim_map[self.sub_anim_combo.currentIndex()]
        }
        
        # Trend Config (to be saved separately or processed by caller)
        competitors = []
        for i in range(self.trend_competitor_list.count()):
            competitors.append(self.trend_competitor_list.item(i).text())
            
        data['trend_config'] = {
            'competitors': competitors,
            'search_keyword': self.trend_keyword_input.text().strip(),
            'min_subscribers': self.trend_min_subs.value(),
            'min_views': self.trend_min_views.value(),
            'min_score': self.trend_min_score.value()
        }
        
        return data


class ShortsFactoryGUI(QMainWindow):
    """Main GUI window for Shorts Factory."""
    
    
    def __init__(self):
        super().__init__()
        self.is_startup = True
        QTimer.singleShot(2000, self.end_startup_phase)
        self.setWindowTitle("🎬 Shorts Factory - 초저비용 고효율 하이브리드 숏폼 자동화")
        self.setGeometry(100, 100, 1000, 600)
        
        # Worker Thread Signals
        self.signals = WorkerSignals()
        self.signals.progress.connect(self.update_progress)
        self.signals.finished.connect(self.generation_finished)
        self.signals.error.connect(self.generation_error)
        self.signals.upload_finished.connect(self.handle_upload_finished)
        self.signals.topic_generated.connect(self.on_topic_generated)
        
        # Output Redirector
        self.redirector = StreamRedirector()
        self.redirector.text_written.connect(self.update_progress_log)
        # Redirect stdout/stderr to capture tqdm output (Moved from show_update_dialog)
        sys.stderr = self.redirector 
        
        # Check if .env is configured
        self.env_configured = self._check_env_configured()
        
        # Load License
        license_manager.load_license_from_file()

        # Setup UI
        self.setup_ui()
        
        # License check - MUST be after setup_ui
        self.update_license_display()
        
        # Load initial data
        self.load_settings()
        self.load_channels()

        # Check for updates (Auto-Updater)
        from version_manager import version_checker, open_update_url
        self.version_checker = version_checker
        self.version_checker.update_available.connect(self.show_update_dialog)
        self.version_checker.check_version()

    def end_startup_phase(self):
        """End the startup phase."""
        self.is_startup = False
        
        # Show warning if not configured (Moved from show_update_dialog)
        if not self.env_configured:
            # Ensure we are on the main thread (QTimer calls are on main thread)
            self.tabs.setCurrentIndex(2)  # Switch to settings tab
            QMessageBox.warning(
                self,
                "설정 필요",
                "API 키가 설정되지 않았습니다.\n\n"
                "설정 탭에서 Gemini API 키와 Fal.ai API 키를 입력한 후\n"
                "'설정 저장' 버튼을 클릭해주세요."
            )

    def show_update_dialog(self, new_version, download_url):
        """Show update notification."""
        reply = QMessageBox.question(
            self, "업데이트 알림",
            f"새로운 버전(v{new_version})이 출시되었습니다!\n지금 다운로드하시겠습니까?",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            from version_manager import open_update_url
            open_update_url(download_url)

    def _check_env_configured(self):
        """Check if .env file has required API keys."""
        try:
            if not ENV_FILE.exists():
                return False
            
            with open(ENV_FILE, 'r', encoding='utf-8') as f:
                content = f.read()
                
                # Check for GEMINI_API_KEY
                has_gemini = False
                for line in content.split('\n'):
                    if line.strip().startswith('GEMINI_API_KEY='):
                        key_value = line.split('=', 1)[1].strip()
                        if key_value and 'your_' not in key_value.lower() and len(key_value) > 10:
                            has_gemini = True
                            break
                
                # Check for FAL_KEY
                has_fal = False
                for line in content.split('\n'):
                    if line.strip().startswith('FAL_KEY='):
                        key_value = line.split('=', 1)[1].strip().strip("'\"")
                        if key_value and 'your_' not in key_value.lower() and len(key_value) > 10:
                            has_fal = True
                            break
                
                return has_gemini and has_fal
        except:
            return False
    
    def setup_ui(self):
        """Setup the user interface."""
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        layout = QVBoxLayout(central_widget)
        
        # Title
        title = QLabel("🎬 Shorts Factory")
        title_font = QFont()
        title_font.setPointSize(24)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        
        subtitle = QLabel("초저비용 고효율 하이브리드 숏폼 자동화 시스템")
        subtitle.setAlignment(Qt.AlignCenter)
        layout.addWidget(subtitle)
        
        # Tab widget
        self.tabs = QTabWidget()
        self.tabs.addTab(self.create_shorts_tab(), "🎥 쇼츠 제작 (트렌드 발굴)")
        self.tabs.addTab(self.create_channels_tab(), "📺 채널 관리")
        # self.tabs.addTab(self.create_trend_settings_tab(), "⚙️ 트렌드 설정") # Moved to Channel Dialog
        self.tabs.addTab(self.create_settings_tab(), "🔧 시스템 설정")
        self.tabs.addTab(self.create_license_tab(), "🔑 라이선스")
        layout.addWidget(self.tabs)
    
    def create_shorts_tab(self):
        """Create the shorts creation tab."""
        tab = QWidget()
        tab_layout = QVBoxLayout(tab)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        
        content_widget = QWidget()
        layout = QVBoxLayout(content_widget)
        
        # --- Trend Discovery Section (Integrated) ---
        trend_group = QGroupBox("트렌드 발굴 및 채널 선택")
        trend_layout = QVBoxLayout()
        
        # Channel Selection (Moved here)
        ch_layout = QHBoxLayout()
        ch_layout.addWidget(QLabel("채널 선택:"))
        self.channel_combo = QComboBox()
        self.channel_combo.currentIndexChanged.connect(self.on_channel_changed)
        ch_layout.addWidget(self.channel_combo)
        trend_layout.addLayout(ch_layout)
        
        self.channel_info = QLabel("")
        self.channel_info.setWordWrap(True)
        self.channel_info.setStyleSheet("color: #666; padding: 5px; background: #f5f5f5; border-radius: 5px; margin-bottom: 10px;")
        trend_layout.addWidget(self.channel_info)
        
        # Scan Controls
        scan_layout = QHBoxLayout()
        scan_btn = QPushButton("🔍 트렌드 스캔 (경쟁사/키워드 분석)")
        scan_btn.setMinimumHeight(35)
        scan_btn.setCursor(Qt.PointingHandCursor)
        scan_btn.clicked.connect(self.scan_trends)
        scan_btn.setStyleSheet("background-color: #6f42c1; color: white; font-weight: bold; border-radius: 5px;")
        scan_layout.addWidget(scan_btn)
        trend_layout.addLayout(scan_layout)
        
        # Trend Results List
        self.trend_list = QListWidget()
        self.trend_list.setMaximumHeight(150) # Limit height to save space
        self.trend_list.setAlternatingRowColors(True)
        self.trend_list.itemClicked.connect(self.on_trend_item_clicked) # Single click to populate
        self.trend_list.itemDoubleClicked.connect(self.on_trend_item_double_clicked) # Double click to analyze & populate
        self.trend_list.setToolTip("항목을 클릭하면 주제가 선택되고, 더블 클릭하면 AI가 분석하여 제목/설명을 자동 생성합니다.")
        trend_layout.addWidget(self.trend_list)
        
        trend_group.setLayout(trend_layout)
        layout.addWidget(trend_group)
        
        # --- Topic Section ---
        topic_group = QGroupBox("주제 및 대본 설정")
        topic_layout = QVBoxLayout()
        
        # Language Selection
        lang_layout = QHBoxLayout()
        lang_layout.addWidget(QLabel("대본 언어:"))
        self.language_combo = QComboBox()
        self.language_combo.addItems(["Korean (한국어)", "English (영어)"])
        lang_layout.addWidget(self.language_combo)
        topic_layout.addLayout(lang_layout)
        
        # Auto topic button
        auto_topic_btn = QPushButton("🎲 AI가 주제 자동 생성 (랜덤)")
        auto_topic_btn.setAutoDefault(False)
        auto_topic_btn.setDefault(False)
        auto_topic_btn.setCursor(Qt.PointingHandCursor)
        auto_topic_btn.clicked.connect(self.generate_random_topic)
        auto_topic_btn.setStyleSheet("""
            QPushButton {
                background: #17a2b8;
                color: white;
                padding: 8px;
                border-radius: 5px;
                font-weight: bold;
                border: none;
            }
            QPushButton:hover {
                background: #138496;
                margin-top: 1px;
            }
        """)
        topic_layout.addWidget(auto_topic_btn)
        
        self.topic_input = QTextEdit()
        self.topic_input.setPlaceholderText("예: 조선시대 궁중 스캔들\n\n트렌드 리스트를 클릭하거나 직접 입력하세요.")
        self.topic_input.setMaximumHeight(80)
        topic_layout.addWidget(self.topic_input)
        
        topic_group.setLayout(topic_layout)
        layout.addWidget(topic_group)

        # SEO Metadata Group
        meta_group = QGroupBox("영상 정보 (SEO)")
        meta_layout = QFormLayout()
        
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("영상 제목 (자동 생성됨)")
        meta_layout.addRow("제목:", self.title_input)
        
        self.desc_input = QTextEdit()
        self.desc_input.setPlaceholderText("영상 설명 (자동 생성됨)")
        self.desc_input.setMaximumHeight(80)
        meta_layout.addRow("설명:", self.desc_input)
        
        meta_group.setLayout(meta_layout)
        layout.addWidget(meta_group)
        
        # Background Music Selection
        music_group = QGroupBox("배경 음악 (선택사항)")
        music_layout = QHBoxLayout()
        
        self.music_path_input = QLineEdit()
        self.music_path_input.setPlaceholderText("배경 음악 파일 (.mp3, .wav) 선택...")
        self.music_path_input.setReadOnly(True)
        music_layout.addWidget(self.music_path_input)
        
        music_btn = QPushButton("📂 파일 선택")
        music_btn.setCursor(Qt.PointingHandCursor)
        music_btn.clicked.connect(self.select_music_file)
        music_btn.setStyleSheet("background: #6c757d; color: white; padding: 5px 10px; border-radius: 4px; font-weight: bold;")
        music_layout.addWidget(music_btn)
        
        music_group.setLayout(music_layout)
        layout.addWidget(music_group)
        
        # Upload Settings
        upload_group = QGroupBox("업로드 설정")
        upload_layout = QFormLayout()
        
        # Privacy Status
        self.privacy_combo = QComboBox()
        self.privacy_combo.addItems(["비공개 (Private)", "공개 (Public)", "일부 공개 (Unlisted)"])
        upload_layout.addRow("공개 상태:", self.privacy_combo)
        
        # Schedule
        self.schedule_chk = QCheckBox("예약 업로드")
        self.schedule_chk.stateChanged.connect(self.toggle_schedule)
        upload_layout.addRow("", self.schedule_chk)
        
        # Date/Time Layout
        dt_layout = QHBoxLayout()
        
        # Date Picker
        self.schedule_date = QDateEdit()
        self.schedule_date.setCalendarPopup(True)
        self.schedule_date.setDisplayFormat("yyyy-MM-dd")
        self.schedule_date.setDate(QDate.currentDate().addDays(1)) # Default tomorrow
        self.schedule_date.setEnabled(False)
        dt_layout.addWidget(self.schedule_date)
        
        # Time Picker (ComboBox)
        self.schedule_time_combo = QComboBox()
        # Generate 15-min intervals
        for h in range(24):
            for m in range(0, 60, 15):
                self.schedule_time_combo.addItem(f"{h:02d}:{m:02d}")
        self.schedule_time_combo.setCurrentText("18:00") # Default 6 PM
        self.schedule_time_combo.setEnabled(False)
        dt_layout.addWidget(self.schedule_time_combo)
        
        upload_layout.addRow("예약 시간:", dt_layout)
        
        # Auto Upload Checkbox
        self.auto_upload_chk = QCheckBox("생성 즉시 자동 업로드 (위 설정 적용)")
        self.auto_upload_chk.setCursor(Qt.PointingHandCursor)
        self.auto_upload_chk.setStyleSheet("font-weight: bold; color: #d63384;")
        upload_layout.addRow("", self.auto_upload_chk)
        
        upload_group.setLayout(upload_layout)
        layout.addWidget(upload_group)
        
        # Generation Options
        gen_options_group = QGroupBox("생성 옵션")
        gen_options_layout = QVBoxLayout()
        
        # Video Strategy Selection
        video_strategy_layout = QHBoxLayout()
        video_strategy_layout.addWidget(QLabel("비디오 생성 전략:"))
        self.video_strategy_combo = QComboBox()
        self.video_strategy_combo.addItems([
            "첫 장면만 AI 비디오 (Hook Only)", 
            "모든 장면 AI 비디오 (All Scenes)", 
            "이미지만 생성 (No Video)",
            "직접 지정 (Custom Scenes)"
        ])
        self.video_strategy_combo.currentIndexChanged.connect(self.toggle_custom_scenes_input)
        video_strategy_layout.addWidget(self.video_strategy_combo)
        gen_options_layout.addLayout(video_strategy_layout)

        # Custom Scenes Input (Hidden by default)
        self.custom_video_scenes_input = QLineEdit()
        self.custom_video_scenes_input.setPlaceholderText("비디오를 생성할 장면 번호 (예: 1, 3, 5-7)")
        self.custom_video_scenes_input.setVisible(False)
        gen_options_layout.addWidget(self.custom_video_scenes_input)
        
        # Resolution Selection
        res_layout = QHBoxLayout()
        res_layout.addWidget(QLabel("해상도 선택:"))
        self.resolution_combo = QComboBox()
        self.resolution_combo.addItems(["1080p (1080x1920) - 기본", "720p (720x1280)"])
        res_layout.addWidget(self.resolution_combo)
        gen_options_layout.addLayout(res_layout)
        
        gen_options_group.setLayout(gen_options_layout)
        layout.addWidget(gen_options_group)
        
        # Generate button
        self.generate_btn = QPushButton("🎬 쇼츠 생성 시작")
        self.generate_btn.setCursor(Qt.PointingHandCursor)
        self.generate_btn.setMinimumHeight(50)
        self.generate_btn.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #667eea, stop:1 #764ba2);
                color: white;
                font-size: 16px;
                font-weight: bold;
                border-radius: 8px;
                border: none;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #5568d3, stop:1 #6a3f8f);
                margin-top: 2px;
            }
            QPushButton:pressed {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #4a5bb1, stop:1 #5a3278);
                margin-top: 4px;
            }
            QPushButton:disabled {
                background: #cccccc;
            }
        """)
        self.generate_btn.clicked.connect(self.start_generation)
        layout.addWidget(self.generate_btn)
        
        # Progress
        progress_group = QGroupBox("진행 상황")
        progress_layout = QVBoxLayout()
        
        self.progress_label = QLabel("대기 중...")
        progress_layout.addWidget(self.progress_label)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        progress_layout.addWidget(self.progress_bar)
        
        progress_group.setLayout(progress_layout)
        layout.addWidget(progress_group)
        
        layout.addStretch()
        
        content_widget.setLayout(layout)
        scroll.setWidget(content_widget)
        tab_layout.addWidget(scroll)
        
        return tab

        
        # --- Configuration Section ---
        config_group = QGroupBox("경쟁사 및 키워드 설정")
        config_layout = QVBoxLayout()
        
        # Channel Selector
        ch_layout = QHBoxLayout()
        ch_layout.addWidget(QLabel("설정할 채널:"))
        self.trend_channel_combo = QComboBox()
        self.trend_channel_combo.currentIndexChanged.connect(self.load_trend_config)
        ch_layout.addWidget(self.trend_channel_combo)
        config_layout.addLayout(ch_layout)
        
        # Category Input
        cat_layout = QHBoxLayout()
        cat_layout.addWidget(QLabel("카테고리:"))
        self.trend_category_input = QLineEdit()
        cat_layout.addWidget(self.trend_category_input)
        config_layout.addLayout(cat_layout)
        
        # Search Keyword Input (New)
        kw_layout = QHBoxLayout()
        kw_layout.addWidget(QLabel("검색 키워드 (경쟁사 미지정 시 사용):"))
        self.trend_keyword_input = QLineEdit()
        self.trend_keyword_input.setPlaceholderText("예: 역사, 미스터리 (비워두면 카테고리 사용)")
        kw_layout.addWidget(self.trend_keyword_input)
        config_layout.addLayout(kw_layout)
        
        # Filters Group
        filter_group = QGroupBox("필터 조건")
        filter_layout = QGridLayout()
        
        filter_layout.addWidget(QLabel("최소 구독자 수:"), 0, 0)
        self.trend_min_subs = QSpinBox()
        self.trend_min_subs.setRange(0, 100000000)
        self.trend_min_subs.setSingleStep(1000)
        self.trend_min_subs.setSuffix("명")
        filter_layout.addWidget(self.trend_min_subs, 0, 1)
        
        filter_layout.addWidget(QLabel("최소 조회수:"), 0, 2)
        self.trend_min_views = QSpinBox()
        self.trend_min_views.setRange(0, 100000000)
        self.trend_min_views.setSingleStep(1000)
        self.trend_min_views.setSuffix("회")
        filter_layout.addWidget(self.trend_min_views, 0, 3)
        
        filter_layout.addWidget(QLabel("최소 성과 점수:"), 1, 0)
        self.trend_min_score = QDoubleSpinBox()
        self.trend_min_score.setRange(0.1, 100.0)
        self.trend_min_score.setSingleStep(0.1)
        self.trend_min_score.setValue(2.0)
        filter_layout.addWidget(self.trend_min_score, 1, 1)
        
        filter_group.setLayout(filter_layout)
        config_layout.addWidget(filter_group)
        
        # Competitors List
        config_layout.addWidget(QLabel("경쟁사 채널 ID 목록:"))
        self.trend_competitor_list = QListWidget()
        self.trend_competitor_list.setMaximumHeight(100)
        config_layout.addWidget(self.trend_competitor_list)
        
        # Add/Remove Competitors
        comp_btn_layout = QHBoxLayout()
        self.trend_competitor_input = QLineEdit()
        self.trend_competitor_input.setPlaceholderText("추가할 경쟁사 채널 ID 입력")
        comp_btn_layout.addWidget(self.trend_competitor_input)
        
        add_comp_btn = QPushButton("추가")
        add_comp_btn.clicked.connect(self.add_competitor)
        comp_btn_layout.addWidget(add_comp_btn)
        
        del_comp_btn = QPushButton("선택 삭제")
        del_comp_btn.clicked.connect(self.remove_competitor)
        comp_btn_layout.addWidget(del_comp_btn)
        
        config_layout.addLayout(comp_btn_layout)
        
        # Save Config Button
        save_config_btn = QPushButton("💾 설정 저장")
        save_config_btn.clicked.connect(self.save_trend_config)
        config_layout.addWidget(save_config_btn)
        
        config_group.setLayout(config_layout)
        layout.addWidget(config_group)
        
        # Initialize Config UI
        # self.refresh_trend_channels()
        
        return tab

    def toggle_custom_scenes_input(self):
        """Show/Hide custom scenes input based on selection."""
        is_custom = self.video_strategy_combo.currentText().startswith("직접 지정")
        self.custom_video_scenes_input.setVisible(is_custom)









    def scan_trends(self):
        """Run the trend hunter scan."""
        self.trend_list.clear()
        self.trend_list.addItem("⏳ 스캔 중... 잠시만 기다려주세요.")
        QApplication.processEvents()
        
        # Run in background thread to avoid freezing UI
        # For simplicity in this step, we'll run it directly but normally should be threaded
        # Since the user asked for integration, let's try to make it usable.
        
        try:
            # Get selected channel from Shorts tab combo
            channel_data = self.channel_combo.currentData()
            selected_channel = channel_data['channel_id'] if channel_data else None
            
            # Ensure config is up to date
            trend_hunter.config = trend_hunter._load_config()
            
            # Run scan for selected channel only
            results = trend_hunter.run(target_channel_id=selected_channel)
            self.trend_list.clear()
            
            if not results:
                self.trend_list.addItem("검색된 트렌드가 없습니다.")
                return
                
            for item in results:
                target_ch = item['target_channel_id']
                score = item['performance_score']
                title = item['reference_title']
                keyword = item['detected_keyword']
                
                display_text = f"[{target_ch}] (Score: {score}) {title}"
                
                list_item = QListWidgetItem(display_text)
                list_item.setData(Qt.UserRole, item) # Store full data
                self.trend_list.addItem(list_item)
                
        except Exception as e:
            self.trend_list.clear()
            self.trend_list.addItem(f"❌ 오류 발생: {str(e)}")
            print(f"Trend scan error: {e}")

    def on_trend_item_clicked(self, item):
        """Handle click on trend item (Populate topic)."""
        data = item.data(Qt.UserRole)
        if not data:
            return
            
        keyword = data['detected_keyword']
        ref_title = data['reference_title']
        
        # Populate Topic Input
        self.topic_input.setPlainText(f"{keyword} - {ref_title}")
        
        # Optional: Flash effect or status update to indicate selection
        self.progress_label.setText(f"주제 선택됨: {keyword}")

    def on_trend_item_double_clicked(self, item):
        """Handle double click on trend item (Analyze & Auto-populate)."""
        data = item.data(Qt.UserRole)
        if not data:
            return
            
        # Show loading status
        self.progress_label.setText("🤖 트렌드 분석 및 메타데이터 생성 중...")
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0) # Indeterminate
        QApplication.processEvents()
        
        try:
            # Get selected language
            lang_text = self.language_combo.currentText()
            language = 'English' if 'English' in lang_text else 'Korean'
            
            # Generate Metadata
            metadata = script_engine.generate_metadata_from_trend(data, language=language)
            
            # Populate Fields
            self.title_input.setText(metadata.get('title', ''))
            self.desc_input.setPlainText(metadata.get('description', ''))
            
            # Update Topic with Hook if available, otherwise keep default
            if metadata.get('hook'):
                self.topic_input.setPlainText(metadata['hook'])
            
            self.progress_label.setText("✅ 분석 완료! 제목, 설명, 주제가 자동 입력되었습니다.")
            
        except Exception as e:
            self.progress_label.setText(f"❌ 분석 실패: {e}")
            print(f"Analysis error: {e}")
        finally:
            self.progress_bar.setVisible(False)
            self.progress_bar.setRange(0, 100)

    
    def create_channels_tab(self):
        """Create the channel management tab."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        # Channel list
        list_group = QGroupBox("채널 목록")
        list_layout = QVBoxLayout()
        
        self.channels_list = QListWidget()
        self.channels_list.itemDoubleClicked.connect(self.edit_channel)
        list_layout.addWidget(self.channels_list)
        
        list_group.setLayout(list_layout)
        layout.addWidget(list_group)
        
        # Buttons
        btn_layout = QHBoxLayout()
        
        self.add_btn = QPushButton("➕ 채널 추가")
        self.add_btn.clicked.connect(self.add_channel)
        self.add_btn.setStyleSheet("QPushButton { background: #28a745; color: white; padding: 10px; font-weight: bold; }")
        btn_layout.addWidget(self.add_btn)
        
        edit_btn = QPushButton("✏️ 채널 편집")
        edit_btn.clicked.connect(self.edit_channel)
        edit_btn.setStyleSheet("QPushButton { background: #ffc107; color: black; padding: 10px; font-weight: bold; }")
        btn_layout.addWidget(edit_btn)
        
        delete_btn = QPushButton("🗑️ 채널 삭제")
        delete_btn.clicked.connect(self.delete_channel)
        delete_btn.setStyleSheet("QPushButton { background: #dc3545; color: white; padding: 10px; font-weight: bold; }")
        btn_layout.addWidget(delete_btn)
        
        layout.addLayout(btn_layout)
        
        return tab
        
    def create_license_tab(self):
        """Create the license management tab."""
        from license_manager import license_manager
        
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        # 1. Current Status Group
        status_group = QGroupBox("현재 라이선스 상태")
        status_layout = QFormLayout()
        
        self.tier_label = QLabel("Scannering...")
        self.tier_label.setStyleSheet("font-weight: bold; font-size: 14px; color: blue;")
        status_layout.addRow("현재 등급:", self.tier_label)
        
        self.mid_label = QLabel(f"{license_manager.machine_id}")
        self.mid_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        
        # Copy Button
        copy_btn = QPushButton("복사")
        copy_btn.setFixedWidth(60)
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(license_manager.machine_id))
        
        mid_layout = QHBoxLayout()
        mid_layout.addWidget(self.mid_label)
        mid_layout.addWidget(copy_btn)
        
        status_layout.addRow("내 머신 ID:", mid_layout)
        
        status_group.setLayout(status_layout)
        layout.addWidget(status_group)
        
        # 2. Register Key Group
        reg_group = QGroupBox("라이선스 키 등록")
        reg_layout = QVBoxLayout()
        
        reg_layout.addWidget(QLabel("판매자로부터 받은 라이선스 키를 입력하세요."))
        self.license_key_input = QTextEdit()
        self.license_key_input.setPlaceholderText("여기에 키를 붙여넣으세요...")
        self.license_key_input.setMaximumHeight(80)
        reg_layout.addWidget(self.license_key_input)
        
        reg_btn = QPushButton("🔐 라이선스 등록 / 갱신")
        reg_btn.clicked.connect(self.register_license)
        reg_btn.setStyleSheet("background-color: #007bff; color: white; font-weight: bold; padding: 8px;")
        reg_layout.addWidget(reg_btn)
        
        reg_group.setLayout(reg_layout)
        layout.addWidget(reg_group)
        
        # 3. Help Text
        help_lbl = QLabel(
            "※ PC를 변경하거나 포맷한 경우, 판매자에게 '내 머신 ID'를 보내 재발급 받으세요.\n"
            "※ 라이선스 등급에 따라 생성 가능한 채널 수가 제한됩니다."
        )
        help_lbl.setStyleSheet("color: gray;")
        layout.addWidget(help_lbl)
        
        layout.addStretch()
        
        # Initial Update
        self.update_license_display()
        
        return tab

    def update_license_display(self):
        """Update license UI and enable/disable features."""
        from license_manager import license_manager
        
        # Try to load saved license from config (if any)
        # Note: In a real app, we should save/load the key from a file.
        # For now, we assume runtime only or we need a save mechanism.
        # Let's add a simple load from .env or config_license.json if needed
        # But for this MVP, we rely on the object state.
        
        tier = license_manager.get_tier_name()
        self.tier_label.setText(f"{tier} (최대 {license_manager.max_channels}개 채널)")
        
        # Update Window Title
        self.setWindowTitle(f"ShortsFactory Ultra - [{tier} License]")
        
    def register_license(self):
        """Handle license registration."""
        from license_manager import license_manager
        
        key = self.license_key_input.toPlainText().strip()
        if not key:
            QMessageBox.warning(self, "경고", "라이선스 키를 입력해주세요.")
            return
            
        if license_manager.validate_license(key):
            QMessageBox.information(self, "성공", "라이선스가 성공적으로 등록되었습니다!")
            self.update_license_display()
            # Save key to file (mvp: license.key)
            try:
                with open("license.key", "w") as f:
                    f.write(key)
            except:
                pass
        else:
            QMessageBox.critical(self, "오류", "유효하지 않은 라이선스 키입니다.\n머신 ID가 일치하는지 확인하세요.")

    def create_settings_tab(self):
        """Create the settings tab for distribution."""
        tab = QWidget()
        main_layout = QVBoxLayout(tab)
        
        # Scroll Area for settings
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        
        content_widget = QWidget()
        layout = QVBoxLayout(content_widget)
        layout.setSpacing(15)
        
        # ============================================
        # API Settings Group
        # ============================================
        api_group = QGroupBox("🔑 API 키 설정")
        api_layout = QVBoxLayout()
        
        # Gemini API Key
        gemini_row = QHBoxLayout()
        self.gemini_key_input = QLineEdit()
        self.gemini_key_input.setEchoMode(QLineEdit.Password)
        self.gemini_key_input.setPlaceholderText("Google AI Studio에서 발급받은 API 키")
        gemini_row.addWidget(QLabel("Gemini API Key:"))
        gemini_row.addWidget(self.gemini_key_input, 1)
        
        gemini_test_btn = QPushButton("테스트")
        gemini_test_btn.setFixedWidth(60)
        gemini_test_btn.clicked.connect(self.test_gemini_api)
        gemini_row.addWidget(gemini_test_btn)
        gemini_test_btn.clicked.connect(self.test_gemini_api)
        gemini_row.addWidget(gemini_test_btn)
        api_layout.addLayout(gemini_row)


        
        gemini_help = QLabel('<a href="https://aistudio.google.com">API 키 발급받기 →</a>')
        gemini_help.setOpenExternalLinks(True)
        gemini_help.setStyleSheet("color: #888; font-size: 11px;")
        api_layout.addWidget(gemini_help)
        
        # Fal.ai API Key
        fal_row = QHBoxLayout()
        self.fal_key_input = QLineEdit()
        self.fal_key_input.setEchoMode(QLineEdit.Password)
        self.fal_key_input.setPlaceholderText("fal.ai에서 발급받은 API 키")
        fal_row.addWidget(QLabel("Fal.ai API Key:"))
        fal_row.addWidget(self.fal_key_input, 1)
        
        fal_test_btn = QPushButton("테스트")
        fal_test_btn.setFixedWidth(60)
        fal_test_btn.clicked.connect(self.test_fal_api)
        fal_row.addWidget(fal_test_btn)
        api_layout.addLayout(fal_row)
        
        fal_help = QLabel('<a href="https://fal.ai/dashboard/keys">API 키 발급받기 →</a>')
        fal_help.setOpenExternalLinks(True)
        fal_help.setStyleSheet("color: #888; font-size: 11px;")
        api_layout.addWidget(fal_help)
        api_group.setLayout(api_layout)
        layout.addWidget(api_group)
        
        # ============================================
        # Google Cloud Platform (Vertex AI)
        # ============================================
        vertex_group = QGroupBox("☁️ Google Cloud Platform (Vertex AI)")
        vertex_layout = QVBoxLayout()
        vertex_layout.setSpacing(10)
        
        # 1. Vertex AI Enable Toggle
        self.use_vertex_cb = QCheckBox("Vertex AI 사용 (Gemini 2.5/2.0)")
        self.use_vertex_cb.setToolTip("체크 시 Google Cloud의 Vertex AI를 사용하여 Gemini를 구동합니다. (안정적, 쿼터 제한 없음)")
        self.use_vertex_cb.setStyleSheet("font-weight: bold; color: #2E7D32;")
        vertex_layout.addWidget(self.use_vertex_cb)
        
        # 2. Project ID Input
        pid_row = QHBoxLayout()
        pid_row.addWidget(QLabel("GCP Project ID:"))
        self.gcp_project_input = QLineEdit()
        self.gcp_project_input.setPlaceholderText("예: my-gen-ai-project-12345")
        self.gcp_project_input.setToolTip("Google Cloud Console에서 생성한 프로젝트 ID를 입력하세요.")
        pid_row.addWidget(self.gcp_project_input)
        vertex_layout.addLayout(pid_row)
        
        # 3. Location Input
        loc_row = QHBoxLayout()
        loc_row.addWidget(QLabel("Location (Region):"))
        self.gcp_location_input = QLineEdit()
        self.gcp_location_input.setText("us-central1") # Default recommendation
        self.gcp_location_input.setPlaceholderText("us-central1")
        loc_row.addWidget(self.gcp_location_input)
        vertex_layout.addLayout(loc_row)
        
        # 4. Credentials File Picker
        cred_row = QHBoxLayout()
        cred_row.addWidget(QLabel("인증 키(JSON):"))
        self.gcp_cred_input = QLineEdit()
        self.gcp_cred_input.setPlaceholderText("서비스 계정 키 파일 경로 (.json)")
        cred_row.addWidget(self.gcp_cred_input)
        
        cred_browse_btn = QPushButton("찾기...")
        cred_browse_btn.setFixedWidth(60)
        cred_browse_btn.clicked.connect(self.browse_gcp_cred)
        cred_row.addWidget(cred_browse_btn)
        vertex_layout.addLayout(cred_row)
        
        # Help / Instructions
        help_text = (
            "💡 <b>사용 방법:</b><br>"
            "1. <a href='https://console.cloud.google.com/vertex-ai'>GCP Console</a>에서 'Vertex AI API'를 활성화하세요.<br>"
            "2. 서비스 계정을 만들고 키(JSON)를 다운로드해 여기에 등록하세요.<br>"
            "3. 'Vertex AI 사용'을 체크하면 쿼터 스트레스 없이 <b>Gemini 2.5</b>를 맘껏 쓸 수 있습니다."
        )
        vertex_help = QLabel(help_text)
        vertex_help.setOpenExternalLinks(True)
        vertex_help.setStyleSheet("color: #555; font-size: 11px; background-color: #f0f0f0; padding: 5px; border-radius: 4px;")
        vertex_layout.addWidget(vertex_help)
        
        vertex_group.setLayout(vertex_layout)
        layout.addWidget(vertex_group)
        
        # ============================================
        # Video Output Settings Group
        # ============================================
        video_group = QGroupBox("🎥 영상 출력 설정")
        video_layout = QFormLayout()
        
        # Output directory with browse button
        output_row = QHBoxLayout()
        self.output_dir_input = QLineEdit()
        self.output_dir_input.setPlaceholderText("./output")
        output_row.addWidget(self.output_dir_input)
        
        browse_btn = QPushButton("찾아보기")
        browse_btn.setFixedWidth(80)
        browse_btn.clicked.connect(self.browse_output_dir)
        output_row.addWidget(browse_btn)
        video_layout.addRow("출력 디렉토리:", output_row)
        
        self.video_width_input = QLineEdit()
        self.video_width_input.setPlaceholderText("1080")
        video_layout.addRow("영상 너비:", self.video_width_input)
        
        self.video_height_input = QLineEdit()
        self.video_height_input.setPlaceholderText("1920")
        video_layout.addRow("영상 높이:", self.video_height_input)
        
        video_group.setLayout(video_layout)
        layout.addWidget(video_group)
        
        # ============================================
        # Action Buttons
        # ============================================
        btn_layout = QHBoxLayout()
        
        # Save button
        save_btn = QPushButton("💾 설정 저장")
        save_btn.setMinimumHeight(45)
        save_btn.setStyleSheet("""
            QPushButton {
                background: #28a745;
                color: white;
                font-size: 14px;
                font-weight: bold;
                border-radius: 8px;
            }
            QPushButton:hover {
                background: #218838;
            }
        """)
        save_btn.clicked.connect(self.save_settings)
        btn_layout.addWidget(save_btn)
        
        # Reset button
        reset_settings_btn = QPushButton("🔄 기본값으로 초기화")
        reset_settings_btn.setMinimumHeight(45)
        reset_settings_btn.setStyleSheet("""
            QPushButton {
                background: #dc3545;
                color: white;
                font-size: 14px;
                font-weight: bold;
                border-radius: 8px;
            }
            QPushButton:hover {
                background: #c82333;
            }
        """)
        reset_settings_btn.clicked.connect(self.reset_to_defaults)
        btn_layout.addWidget(reset_settings_btn)
        
        layout.addLayout(btn_layout)
        
        # ============================================
        # YouTube Settings
        # ============================================
        youtube_group = QGroupBox("📺 YouTube 설정")
        youtube_layout = QVBoxLayout()
        
        youtube_info = QLabel(
            "YouTube 업로드를 위해 'client_secrets.json' 파일이 필요합니다.\n"
            "첫 업로드 시 브라우저에서 Google 계정 인증이 필요합니다."
        )
        youtube_info.setWordWrap(True)
        youtube_info.setStyleSheet("color: #666;")
        youtube_layout.addWidget(youtube_info)
        
        reset_login_btn = QPushButton("🔄 YouTube 로그인 초기화")
        reset_login_btn.clicked.connect(self.reset_youtube_login)
        reset_login_btn.setStyleSheet("""
            QPushButton {
                background: #6c757d;
                color: white;
                padding: 8px;
                border-radius: 5px;
            }
            QPushButton:hover {
                background: #5a6268;
            }
        """)
        youtube_layout.addWidget(reset_login_btn)
        
        youtube_group.setLayout(youtube_layout)
        layout.addWidget(youtube_group)
        
        layout.addStretch()
        
        content_widget.setLayout(layout)
        scroll.setWidget(content_widget)
        main_layout.addWidget(scroll)
        
        return tab

    def browse_gcp_cred(self):
        """Browse for GCP Service Account JSON key."""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "GCP 인증 키 선택", "", "JSON Files (*.json)"
        )
        if file_path:
            self.gcp_cred_input.setText(file_path)
    
    def test_gemini_api(self):
        """Test Gemini API key."""
        api_key = self.gemini_key_input.text().strip()
        if not api_key:
            QMessageBox.warning(self, "경고", "Gemini API 키를 입력해주세요.")
            return
        
        self.progress_label.setText("Gemini API 테스트 중...")
        QApplication.processEvents()
        
        try:
            import google.generativeai as genai
            genai.configure(api_key=api_key)
            model = genai.GenerativeModel('gemini-1.5-flash')
            response = model.generate_content("Say 'OK'")
            if response.text:
                QMessageBox.information(self, "성공", "✅ Gemini API 연결 성공!")
            else:
                QMessageBox.warning(self, "경고", "API 응답이 비어있습니다.")
        except Exception as e:
            QMessageBox.critical(self, "오류", f"❌ Gemini API 테스트 실패:\n{str(e)}")
        finally:
            self.progress_label.setText("")
    
    def test_fal_api(self):
        """Test Fal.ai API key."""
        api_key = self.fal_key_input.text().strip()
        if not api_key:
            QMessageBox.warning(self, "경고", "Fal.ai API 키를 입력해주세요.")
            return
        
        import os
        os.environ['FAL_KEY'] = api_key
        
        self.progress_label.setText("Fal.ai API 테스트 중...")
        QApplication.processEvents()
        
        try:
            import fal_client
            # Quick test - just check if we can connect
            result = fal_client.subscribe(
                "fal-ai/flux/schnell",
                arguments={"prompt": "test", "image_size": "square"},
                with_logs=False
            )
            if result and 'images' in result:
                QMessageBox.information(self, "성공", "✅ Fal.ai API 연결 성공!")
            else:
                QMessageBox.warning(self, "경고", "API 응답이 예상과 다릅니다.")
        except Exception as e:
            QMessageBox.critical(self, "오류", f"❌ Fal.ai API 테스트 실패:\n{str(e)}")
        finally:
            self.progress_label.setText("")
    

    
    def browse_output_dir(self):
        """Browse for output directory."""
        dir_path = QFileDialog.getExistingDirectory(self, "출력 디렉토리 선택")
        if dir_path:
            self.output_dir_input.setText(dir_path)
    
    def reset_to_defaults(self):
        """Reset settings to default values."""
        reply = QMessageBox.question(
            self, "확인",
            "모든 설정을 기본값으로 초기화하시겠습니까?\n(API 키는 유지됩니다)",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.gemini_model_combo.setCurrentText("gemini-2.5-flash")
            self.image_model_combo.setCurrentText("fal-ai/nano-banana")
            self.video_model_combo.setCurrentText("fal-ai/minimax/hailuo-2.3-fast/standard/image-to-video")
            self.output_dir_input.setText("./output")
            self.video_width_input.setText("1080")
            self.video_height_input.setText("1920")
            QMessageBox.information(self, "완료", "설정이 기본값으로 초기화되었습니다.")
    
    def load_channels(self, selected_channel_id=None):
        """Load channels from channels.json."""
        if CHANNELS_FILE.exists():
            with open(CHANNELS_FILE, 'r', encoding='utf-8') as f:
                channels = json.load(f)
            
            # Update combo box
            self.channel_combo.clear()
            for channel in channels:
                self.channel_combo.addItem(
                    f"{channel['channel_id']} - {channel['persona']}",
                    channel
                )
            
            # Restore selection if provided
            if selected_channel_id:
                index = self.channel_combo.findData(selected_channel_id, role=Qt.UserRole, flags=Qt.MatchContains) 
                # Note: findData might not work directly with dict, so we loop
                for i in range(self.channel_combo.count()):
                    data = self.channel_combo.itemData(i)
                    if data and data['channel_id'] == selected_channel_id:
                        self.channel_combo.setCurrentIndex(i)
                        break
            
            # Update list widget
            self.channels_list.clear()
            for channel in channels:
                item_text = f"{channel['channel_id']} - {channel['persona']}"
                item = QListWidgetItem(item_text)
                item.setData(Qt.UserRole, channel)
                self.channels_list.addItem(item)
    
    def on_channel_changed(self):
        """Handle channel selection change."""
        channel_data = self.channel_combo.currentData()
        if channel_data:
            info_text = (
                f"페르소나: {channel_data['persona']}\n"
                f"말투/톤: {channel_data['tone']}\n"
                f"음성: {channel_data['voice']}\n"
                f"속도/피치: {channel_data.get('speed', '+0%')} / {channel_data.get('pitch', '+0Hz')}\n"
                f"타겟: {channel_data['audience']}"
            )
            self.channel_info.setText(info_text)
        else:
            self.channel_info.setText("")
    
    def generate_random_topic(self):
        """Generate random topic and metadata using AI (Threaded)."""
        if getattr(self, 'is_startup', False):
             return

        channel_data = self.channel_combo.currentData()
        if not channel_data:
            QMessageBox.warning(self, "경고", "먼저 채널을 선택해주세요.")
            return
        
        self.progress_label.setText("🤖 AI가 주제와 제목을 생성하는 중입니다...")
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0) # Indeterminate
        
        # Disable button to prevent double clicks
        # sender = self.sender()
        # if sender: sender.setEnabled(False) 

        # Start Worker Thread
        thread = Thread(
            target=self.generate_topic_worker,
            args=(channel_data['channel_id'],),
            daemon=True
        )
        thread.start()

    def generate_topic_worker(self, channel_id):
        """Worker thread for topic generation."""
        try:
            # Generate Topic
            topic = script_engine.generate_random_topic(channel_id)
            
            # Generate Metadata
            metadata = script_engine.generate_metadata(channel_id, topic)
            
            result = {
                'topic': topic,
                'title': metadata.get('title', ''),
                'description': metadata.get('description', '')
            }
            
            self.signals.topic_generated.emit(result)
            
        except Exception as e:
            self.signals.error.emit(f"주제 생성 실패: {str(e)}")

    def on_topic_generated(self, data):
        """Handle topic generation results."""
        self.topic_input.setPlainText(data['topic'])
        self.title_input.setText(data['title'])
        self.desc_input.setPlainText(data['description'])
        
        self.progress_label.setText("✅ 주제 및 메타데이터 생성 완료!")
        self.progress_bar.setVisible(False)
        self.progress_bar.setRange(0, 100)
    
    def add_channel(self):
        """Add new channel."""
        from license_manager import license_manager
        
        # Check license limit
        current_count = len(config.channels_config)
        limit = license_manager.max_channels
        
        if current_count >= limit:
            QMessageBox.critical(self, "라이선스 제한", 
                f"현재 라이선스 등급({license_manager.get_tier_name()})에서는 최대 {limit}개의 채널만 생성할 수 있습니다.\n"
                "더 많은 채널을 생성하려면 라이선스를 업그레이드하세요.")
            return

        dialog = ChannelDialog(self)
        if dialog.exec():
            channel_data = dialog.get_channel_data()
            
            # Validate
            if not all([channel_data['channel_id'], channel_data['persona'], 
                       channel_data['tone'], channel_data['voice'], channel_data['audience']]):
                QMessageBox.warning(self, "경고", "모든 필드를 입력해주세요.")
                return
            
            # Load existing channels
            channels = []
            if CHANNELS_FILE.exists():
                with open(CHANNELS_FILE, 'r', encoding='utf-8') as f:
                    channels = json.load(f)
            
            # Check duplicate
            if any(ch['channel_id'] == channel_data['channel_id'] for ch in channels):
                QMessageBox.warning(self, "경고", "이미 존재하는 채널 ID입니다.")
                return
            
            # Separate trend config
            trend_config = channel_data.pop('trend_config', None)
            
            # Add and save channel data
            channels.append(channel_data)
            with open(CHANNELS_FILE, 'w', encoding='utf-8') as f:
                json.dump(channels, f, ensure_ascii=False, indent=2)
            
            # Save trend config
            if trend_config:
                self.save_trend_config_to_file(channel_data['channel_id'], trend_config)
            
            self.load_channels(channel_data['channel_id'])
            QMessageBox.information(self, "성공", "채널이 추가되었습니다!")
    
    def edit_channel(self):
        """Edit selected channel."""
        try:
            current_item = self.channels_list.currentItem()
            if not current_item:
                QMessageBox.warning(self, "경고", "편집할 채널을 선택해주세요.")
                return
            
            channel_data = current_item.data(Qt.UserRole)
            dialog = ChannelDialog(self, channel_data)
            
            if dialog.exec():
                updated_data = dialog.get_channel_data()
                print(f"DEBUG: Saving channel data. Font: '{updated_data.get('font')}'")
                
                # Separate trend config
                trend_config = updated_data.pop('trend_config', None)
                
                # Load and update
                with open(CHANNELS_FILE, 'r', encoding='utf-8') as f:
                    channels = json.load(f)
                
                for i, ch in enumerate(channels):
                    if ch['channel_id'] == channel_data['channel_id']:
                        channels[i] = updated_data
                        break
                
                with open(CHANNELS_FILE, 'w', encoding='utf-8') as f:
                    json.dump(channels, f, ensure_ascii=False, indent=2)
                
                # Save trend config
                if trend_config:
                    self.save_trend_config_to_file(updated_data['channel_id'], trend_config)
                
                self.load_channels(updated_data['channel_id'])
                QMessageBox.information(self, "성공", "채널 정보가 수정되었습니다!")
        except Exception as e:
            import traceback
            traceback.print_exc()
            QMessageBox.critical(self, "오류", f"채널 편집 중 오류 발생:\n{str(e)}")

    def save_trend_config_to_file(self, channel_id, config_data):
        """Save trend configuration to channel_config.json."""
        try:
            config_file = Path("channel_config.json")
            data = {}
            if config_file.exists():
                with open(config_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            
            # Update or create channel config
            if channel_id not in data:
                data[channel_id] = {}
                
            data[channel_id].update(config_data)
            
            with open(config_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                
        except Exception as e:
            print(f"Error saving trend config: {e}")
    
    def delete_channel(self):
        """Delete selected channel."""
        current_item = self.channels_list.currentItem()
        if not current_item:
            QMessageBox.warning(self, "경고", "삭제할 채널을 선택해주세요.")
            return
        
        channel_data = current_item.data(Qt.UserRole)
        
        reply = QMessageBox.question(
            self, "확인",
            f"'{channel_data['channel_id']}' 채널을 삭제하시겠습니까?",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            with open(CHANNELS_FILE, 'r', encoding='utf-8') as f:
                channels = json.load(f)
            
            channels = [ch for ch in channels if ch['channel_id'] != channel_data['channel_id']]
            
            with open(CHANNELS_FILE, 'w', encoding='utf-8') as f:
                json.dump(channels, f, ensure_ascii=False, indent=2)
            
            self.load_channels()
            QMessageBox.information(self, "성공", "채널이 삭제되었습니다!")
    
    def load_settings(self):
        """Load settings from .env file."""
        env_vars = {}
        
        if ENV_FILE.exists():
            with open(ENV_FILE, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#'):
                        if '=' in line:
                            key, value = line.split('=', 1)
                            env_vars[key.strip()] = value.strip()
        
        # API Keys
        self.gemini_key_input.setText(env_vars.get('GEMINI_API_KEY', ''))
        self.fal_key_input.setText(env_vars.get('FAL_KEY', ''))
        

        
        # Vertex AI Settings
        use_vertex = env_vars.get('USE_VERTEX_AI', 'False').lower() == 'true'
        self.use_vertex_cb.setChecked(use_vertex)
        self.gcp_project_input.setText(env_vars.get('GCP_PROJECT_ID', ''))
        self.gcp_location_input.setText(env_vars.get('GCP_LOCATION', 'us-central1'))
        self.gcp_cred_input.setText(env_vars.get('GCP_CREDENTIALS_PATH', ''))
        
        # Output Settings
        self.output_dir_input.setText(env_vars.get('OUTPUT_DIR', './output'))
        self.video_width_input.setText(env_vars.get('DEFAULT_VIDEO_WIDTH', '1080'))
        self.video_height_input.setText(env_vars.get('DEFAULT_VIDEO_HEIGHT', '1920'))
    
    def save_settings(self):
        """Save settings to .env file."""
        model_selection = "gemini-2.5-flash" # Hardcoded as per user request
        use_vertex = str(self.use_vertex_cb.isChecked())
        
        content = f"""# API Keys
GEMINI_API_KEY={self.gemini_key_input.text()}
FAL_KEY={self.fal_key_input.text()}
GEMINI_MODEL={model_selection}

# Google Cloud Platform (Vertex AI)
USE_VERTEX_AI={use_vertex}
GCP_PROJECT_ID={self.gcp_project_input.text()}
GCP_LOCATION={self.gcp_location_input.text()}
GCP_CREDENTIALS_PATH={self.gcp_cred_input.text()}

# Output Configuration
OUTPUT_DIR={self.output_dir_input.text()}

# Video Settings
DEFAULT_VIDEO_WIDTH={self.video_width_input.text()}
DEFAULT_VIDEO_HEIGHT={self.video_height_input.text()}
DEFAULT_FPS=30
"""
        
        with open(ENV_FILE, 'w', encoding='utf-8') as f:
            f.write(content)
        
        from dotenv import load_dotenv
        load_dotenv(override=True)
        
        # Update run-time engine
        try:
            script_engine.set_model(model_selection)
        except:
            pass
        
        QMessageBox.information(self, "성공", "설정이 저장되었습니다!")
    
    def reset_youtube_login(self):
        """Reset YouTube login by deleting token file."""
        from PySide6.QtWidgets import QInputDialog
        
        # Ask for channel ID
        channel_id, ok = QInputDialog.getText(
            self, "로그인 초기화", "초기화할 채널 ID를 입력하세요:\n(빈칸으로 두면 기본 토큰 'youtube_token.pickle'을 초기화합니다)"
        )
        
        if not ok:
            return
            
        if channel_id.strip():
            token_filename = f"youtube_token_{channel_id.strip()}.pickle"
        else:
            token_filename = "youtube_token.pickle"
            
        token_path = Path(token_filename)
        
        if token_path.exists():
            try:
                token_path.unlink()
                QMessageBox.information(self, "성공", f"'{token_filename}' 로그인 정보가 초기화되었습니다.\n해당 채널로 업로드 시 다시 로그인 창이 뜹니다.")
            except Exception as e:
                QMessageBox.critical(self, "오류", f"초기화 실패: {str(e)}")
        else:
            QMessageBox.information(self, "알림", f"'{token_filename}' 파일을 찾을 수 없습니다.\n아직 로그인하지 않았거나 이미 삭제되었습니다.")

    def toggle_schedule(self, state):
        """Enable/disable schedule time input."""
        # Use isChecked() for reliability as state comparison can sometimes fail
        is_checked = self.schedule_chk.isChecked()
        
        self.schedule_date.setEnabled(is_checked)
        self.schedule_time_combo.setEnabled(is_checked)
        
        if is_checked:
            self.privacy_combo.setCurrentIndex(1) # Force public (visually) for scheduled
            self.privacy_combo.setEnabled(False)
        else:
            self.privacy_combo.setEnabled(True)

    def select_music_file(self):
        """Select background music file."""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "배경 음악 선택", "", "Audio Files (*.mp3 *.wav *.m4a)"
        )
        if file_path:
            self.music_path_input.setText(file_path)

    def start_generation(self):
        """Start shorts generation."""
        channel_data = self.channel_combo.currentData()
        topic = self.topic_input.toPlainText().strip()
        music_path = self.music_path_input.text().strip()
        
        if not channel_data or not topic:
            QMessageBox.warning(self, "입력 오류", "채널과 주제를 모두 입력해주세요.")
            return
        
        self.generate_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_label.setText("생성 시작...")
        
        # Get metadata
        title = self.title_input.text().strip()
        description = self.desc_input.toPlainText().strip()
        tags = getattr(self, 'current_tags', [])
        
        # Get options
        # Get options
        video_strategy = self.video_strategy_combo.currentText()
        custom_scenes_text = self.custom_video_scenes_input.text().strip()
        language = self.language_combo.currentText()
        
        # Parse Custom Scenes
        custom_scenes = []
        if "직접 지정" in video_strategy and custom_scenes_text:
            try:
                parts = custom_scenes_text.split(',')
                for p in parts:
                    if '-' in p:
                        start, end = map(int, p.split('-'))
                        custom_scenes.extend(range(start, end + 1))
                    else:
                        custom_scenes.append(int(p))
            except:
                print("Invalid custom scenes format")

        video_options = {
            "strategy": video_strategy,
            "custom_scenes": custom_scenes
        }

        # Get Resolution
        res_text = self.resolution_combo.currentText()
        if "720p" in res_text:
            width, height = 720, 1280
            resolution_str = "720p"
        else:
            width, height = 1080, 1920
            resolution_str = "1080p"
        
        thread = Thread(
            target=self.generate_shorts_worker,
            args=(channel_data['channel_id'], topic, music_path, title, description, tags, video_options, language, width, height, resolution_str),
            daemon=True
        )
        thread.start()
    
    def generate_shorts_worker(self, channel_id, topic, music_path=None, title=None, description=None, tags=None, video_options=None, language="Korean", width=1080, height=1920, resolution_str="1080p"):
        """Worker thread for shorts generation."""
        # Capture stdout/stderr for tqdm
        original_stdout = sys.stdout
        original_stderr = sys.stderr
        sys.stdout = self.redirector
        sys.stderr = self.redirector
        
        try:
            self.signals.progress.emit(f"대본 생성 중... (해상도: {width}x{height})")
            
            # Helper to update width/height in config if needed? 
            # Actually we should just pass it to engines.
            
            # Update Composer Engine Resolution
            composer_engine.set_resolution(width, height)
            
            # Reload config to get latest channel settings
            config.reload_channels()
            channel_config = config.get_channel_config(channel_id)
            
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_dir = config.get_output_dir() / channel_id / timestamp
            output_dir.mkdir(parents=True, exist_ok=True)
            
            # Convert music path to Path object if provided
            bg_music_path = Path(music_path) if music_path else None
            
            script_data = script_engine.generate_script(channel_id, topic, language)
            
            # Override with UI values if provided
            if title:
                script_data['title'] = title
            if description:
                script_data['description'] = description
            if tags:
                script_data['tags'] = tags
            
            script_path = output_dir / "script.json"
            with open(script_path, 'w', encoding='utf-8') as f:
                json.dump(script_data, f, ensure_ascii=False, indent=2)
            
            # Initialize Media & Effects
            media_factory = MediaFactory()
            effect_processor = EffectProcessor()

            scenes_data = []
            total_scenes = len(script_data['scenes'])
            
            print("\nProcessing scenes based on new content strategy...")
            
            for idx, scene in enumerate(script_data['scenes']):
                scene_idx = scene['scene_index']
                total_msg = f"🎬 Scene {idx + 1}/{total_scenes} Processing..."
                print(f"\n{total_msg}")
                self.signals.progress.emit(total_msg)
                
                # 1. Generate Audio
                audio_path = output_dir / f"scene_{scene_idx}_audio.mp3"
                audio_duration = audio_engine.generate_audio(
                    scene['narration'],
                    channel_config['voice'],
                    audio_path,
                    rate=channel_config.get('speed', '+0%'),
                    pitch=channel_config.get('pitch', '+0Hz')
                )
                
                # 2. Generate Image
                print(f"   📸 Generating image ({config.image_model}) - {width}x{height}...")
                self.signals.progress.emit(f"Scene {scene_idx + 1}: 이미지 생성 중 ({config.image_model})...")
                
                # Use provided prompt or fallback
                img_prompt = scene.get('image_prompt') or scene.get('narration')
                img_url = media_factory.generate_image(img_prompt, width=width, height=height)
                
                image_path = output_dir / f"scene_{scene_idx}.png"
                media_factory.download_file(img_url, str(image_path))
                print(f"   ✅ Image ready: {image_path}")

                video_path = output_dir / f"scene_{scene_idx}.mp4"
                
                # 3. Generate Video (Hunyuan OR OpenCV)
                # Parse Strategy
                strategy = video_options.get('strategy', '')
                should_use_ai_video = False
                
                if "이미지만 생성" in strategy:
                     should_use_ai_video = False
                elif "모든 장면" in strategy:
                     should_use_ai_video = True
                elif "직접 지정" in strategy:
                    if (scene_idx + 1) in video_options.get('custom_scenes', []):
                        should_use_ai_video = True
                else: # Default: Hook Only (Cost Safety)
                    # 💡 Cost Defense Logic: Only generate video for the first scene (Hook)
                    if scene_idx == 0:
                        should_use_ai_video = True
                    else:
                        should_use_ai_video = False
                        
                # 🛑 Safety Override: If 'All Scenes' was somehow selected but we want to save money,
                # we can force check here. For now, trusting the strategy but logging clearly.
                if "모든 장면" in strategy and scene_idx > 0:
                     print(f"💰 [Cost Alert] Generating AI Video for Scene {scene_idx + 1} (Multi-scene strategy active)")

                if should_use_ai_video:
                    print(f"   🌟 Generating Video with AI ({config.video_model}) for Scene {scene_idx + 1}...")
                    self.signals.progress.emit(f"Scene {scene_idx + 1}: AI 비디오 생성 중 ({config.video_model}) - {resolution_str}...")
                    try:
                         # Video Prompt
                         vid_prompt = scene.get('video_prompt') or scene.get('motion_prompt') or "cinematic motion, slow pan"
                         video_url = media_factory.generate_video(img_url, vid_prompt, resolution=resolution_str)
                         media_factory.download_file(video_url, str(video_path))
                         print(f"   ✅ AI Video generated: {video_path}")
                    except Exception as e:
                        print(f"   ⚠️ AI Video failed: {e}. Fallback to OpenCV.")
                        # Fallback to OpenCV if AI fails
                        if not effect_processor.create_zoom_video(str(image_path), str(video_path), duration=audio_duration):
                             raise RuntimeError("Failed to create backup video.")

                else:
                    # OpenCV Zoom Effect (Zero Cost)
                    print(f"   🖼️ Scene {scene_idx + 1}: 이미지 + Zoom (비용 절감 $0)")
                    print("   📉 Generating Video with OpenCV (Zoom/Pan)...")
                    # Randomize direction for variety
                    import random
                    if random.choice([True, False]):
                        if not effect_processor.create_zoom_video(str(image_path), str(video_path), duration=audio_duration):
                            raise RuntimeError("Failed to create zoom video.")
                    else:
                         direction = random.choice(['left', 'right', 'up', 'down'])
                         if not effect_processor.create_pan_video(str(image_path), str(video_path), duration=audio_duration, direction=direction):
                            raise RuntimeError("Failed to create pan video.")
                    
                    print(f"   ✅ OpenCV Video generated: {video_path}")
                
                scene_data = {
                    'scene_index': scene_idx,
                    'narration': scene['narration'],
                    'image_path': image_path,
                    'audio_path': audio_path,
                    'audio_duration': audio_duration,
                    'video_path': video_path # Now we ALWAYS have a video path
                }
                
                scenes_data.append(scene_data)
            
            self.signals.progress.emit("최종 영상 합성 중...")
            final_video_name = f"{channel_id}_{timestamp}.mp4"
            final_video_path = output_dir / final_video_name
            
            composer_engine.compose_final_video(
                scenes_data, 
                final_video_path, 
                bg_music_path,
                title=script_data.get('title', ''),
                
                # Title Styles
                title_font_path=channel_config.get('title_font') or channel_config.get('font'),
                title_font_size=channel_config.get('title_font_size', 80),
                title_color=channel_config.get('title_color', '#FFFFFF'),
                title_border_color=channel_config.get('title_border_color', '#000000'),
                title_bg_enabled=channel_config.get('title_bg_enabled', False),
                title_bg_color=channel_config.get('title_bg_color', '#000000'),
                title_bg_opacity=channel_config.get('title_bg_opacity', 50),
                title_letter_spacing=channel_config.get('title_letter_spacing', 0),
                title_line_spacing=channel_config.get('title_line_spacing', 1.2),
                
                # Subtitle Styles
                subtitle_font_path=channel_config.get('subtitle_font') or channel_config.get('font'),
                subtitle_font_size=channel_config.get('subtitle_font_size', 60),
                subtitle_lines=channel_config.get('subtitle_lines', 2),
                subtitle_color=channel_config.get('subtitle_color', '#FFFFFF'),
                subtitle_border_color=channel_config.get('subtitle_border_color', '#000000'),
                subtitle_bg_enabled=channel_config.get('subtitle_bg_enabled', True),
                subtitle_bg_color=channel_config.get('subtitle_bg_color', '#000000'),
                subtitle_bg_opacity=channel_config.get('subtitle_bg_opacity', 70),
                subtitle_letter_spacing=channel_config.get('subtitle_letter_spacing', 0),
                subtitle_line_spacing=channel_config.get('subtitle_line_spacing', 1.5),
                
                # New Effects
                subtitle_shadow_enabled=channel_config.get('subtitle_shadow_enabled', False),
                subtitle_shadow_color=channel_config.get('subtitle_shadow_color', '#000000'),
                subtitle_shadow_offset=(
                    channel_config.get('subtitle_shadow_offset', 3), 
                    channel_config.get('subtitle_shadow_offset', 3)
                ),
                subtitle_animation=channel_config.get('subtitle_animation', 'none')
            )
            
            # Save metadata for auto upload
            metadata_path = output_dir / "metadata.json"
            with open(metadata_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'title': script_data.get('title', ''),
                    'description': script_data.get('description', ''),
                    'tags': script_data.get('tags', [])
                }, f, ensure_ascii=False, indent=2)
            
            self.signals.finished.emit(str(final_video_path))
            
        except Exception as e:
            self.signals.error.emit(str(e))
        finally:
            sys.stdout = original_stdout
            sys.stderr = original_stderr
    
    def update_progress(self, message):
        """Update progress label."""
        self.progress_label.setText(message)

    def update_progress_log(self, text):
        """Update progress label with tqdm output."""
        # Filter for tqdm-like progress bars
        if "%|" in text and "/" in text:
            # Clean up the text (remove carriage returns)
            clean_text = text.strip().split('\r')[-1]
            self.progress_label.setText(clean_text)
        elif "Generating" in text or "Processing" in text:
             self.progress_label.setText(text.strip())
    
    def generation_finished(self, output_path):
        """Handle generation completion."""
        self.progress_bar.setVisible(False)
        self.generate_btn.setEnabled(True)
        self.progress_label.setText("완료!")
        
        # Check for auto upload
        if self.auto_upload_chk.isChecked():
            self.auto_upload_video(output_path)
            return

        # Ask if user wants to upload to YouTube
        reply = QMessageBox.question(
            self,
            "생성 완료",
            f"쇼츠 영상이 생성되었습니다!\n\n{output_path}\n\n유튜브에 업로드하시겠습니까?",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.upload_to_youtube(output_path)
            
    def auto_upload_video(self, video_path):
        """Handle automatic upload with saved metadata."""
        try:
            video_path = Path(video_path)
            metadata_path = video_path.parent / "metadata.json"
            
            title = ""
            description = ""
            tags = []
            
            if metadata_path.exists():
                with open(metadata_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    title = data.get('title', '')
                    description = data.get('description', '')
                    tags = data.get('tags', [])
            
            # Validate and clean title
            if not title or not title.strip():
                # Fallback to filename if title is empty
                title = video_path.stem
                print(f"⚠️ 제목이 비어있어 파일명을 사용합니다: {title}")
            
            # YouTube title limits: 1-100 characters
            title = title.strip()[:100]
            
            # Remove any leading/trailing special characters that YouTube might reject
            title = title.strip('- ')
            
            if not title:
                title = f"YouTube Short - {video_path.stem}"
                print(f"⚠️ 제목 정제 후 비어있어 기본 제목 사용: {title}")
                
            # Get upload settings
            privacy_map = {0: "private", 1: "public", 2: "unlisted"}
            privacy_status = privacy_map[self.privacy_combo.currentIndex()]
            
            publish_at = None
            publish_at = None
            if self.schedule_chk.isChecked():
                # Construct QDateTime from split inputs
                date = self.schedule_date.date()
                time_str = self.schedule_time_combo.currentText()
                h, m = map(int, time_str.split(':'))
                time = QTime(h, m)
                dt = QDateTime(date, time)
                
                # Convert to ISO 8601 string (UTC)
                py_dt = dt.toPython()
                # Assuming local time input, convert to UTC for API
                import datetime
                utc_dt = py_dt.astimezone(datetime.timezone.utc)
                publish_at = utc_dt.strftime('%Y-%m-%dT%H:%M:%S.000Z')
                
            self.progress_label.setText("유튜브 자동 업로드 중...")
            self.progress_bar.setVisible(True)
            
            thread = Thread(
                target=self.youtube_upload_worker,
                args=(str(video_path), title, description, tags, privacy_status, publish_at),
                daemon=True
            )
            thread.start()
            
        except Exception as e:
            QMessageBox.critical(self, "오류", f"자동 업로드 준비 실패: {str(e)}")

    def upload_to_youtube(self, video_path):
        """Upload video to YouTube (Manual)."""
        # Try to load metadata for pre-filling
        video_path = Path(video_path)
        metadata_path = video_path.parent / "metadata.json"
        default_title = ""
        default_desc = ""
        
        if metadata_path.exists():
            try:
                with open(metadata_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    default_title = data.get('title', '')
                    default_desc = data.get('description', '')
            except:
                pass

        # Get defaults from UI
        default_privacy_idx = self.privacy_combo.currentIndex()
        default_is_scheduled = self.schedule_chk.isChecked()
        
        # Construct default datetime from UI inputs
        date = self.schedule_date.date()
        time_str = self.schedule_time_combo.currentText()
        h, m = map(int, time_str.split(':'))
        time = QTime(h, m)
        default_schedule_dt = QDateTime(date, time)

        # Show Upload Dialog
        dialog = UploadDialog(
            self, 
            title=default_title, 
            description=default_desc,
            privacy_index=default_privacy_idx,
            is_scheduled=default_is_scheduled,
            schedule_dt=default_schedule_dt
        )
        
        if not dialog.exec():
            return
            
        data = dialog.get_data()
        
        title = data['title']
        description = data['description']
        privacy_index = data['privacy_index']
        is_scheduled = data['is_scheduled']
        schedule_dt = data['schedule_dt']
        
        if not title:
            QMessageBox.warning(self, "경고", "제목을 입력해주세요.")
            return

        # Prepare upload settings
        privacy_map = {0: "private", 1: "public", 2: "unlisted"}
        privacy_status = privacy_map[privacy_index]
        
        publish_at = None
        if is_scheduled:
            import datetime
            dt = schedule_dt.toPython()
            utc_dt = dt.astimezone(datetime.timezone.utc)
            publish_at = utc_dt.strftime('%Y-%m-%dT%H:%M:%S.000Z')
        
        # Upload in background
        self.progress_label.setText("유튜브 업로드 중...")
        self.progress_bar.setVisible(True)
        
        thread = Thread(
            target=self.youtube_upload_worker,
            args=(str(video_path), title, description, None, privacy_status, publish_at),
            daemon=True
        )
        thread.start()
    
    def youtube_upload_worker(self, video_path, title, description, tags=None, privacy_status="private", publish_at=None):
        """Worker thread for YouTube upload."""
        if tags is None:
            tags = ["shorts", "유튜브쇼츠"]
            
        try:
            # Derive channel_id from video path to use specific token
            # Path structure: output/{channel_id}/{timestamp}/{filename}.mp4
            video_path_obj = Path(video_path)
            # Parent is timestamp, Parent's parent is channel_id
            channel_id = video_path_obj.parent.parent.name
            
            # Use specific token file for this channel
            token_file = f"youtube_token_{channel_id}.pickle"
            
            print(f"🔑 Using token file: {token_file} for channel: {channel_id}")
            
            video_id = youtube_uploader.upload_video(
                video_path=video_path,
                title=title,
                description=description,
                tags=tags,
                privacy_status=privacy_status,
                publish_at=publish_at,
                token_file=token_file
            )
            
            if video_id:
                video_url = f"https://www.youtube.com/watch?v={video_id}"
                self.signals.progress.emit("업로드 완료!")
                
                # Emit signal to show success message in main thread
                status_msg = {
                    "private": "비공개 (Private)",
                    "public": "공개 (Public)",
                    "unlisted": "일부 공개 (Unlisted)"
                }.get(privacy_status, privacy_status)
                
                if publish_at:
                    status_msg = f"예약됨 ({publish_at})"
                
                message = (
                    f"유튜브 업로드가 완료되었습니다!\n\n"
                    f"Channel: {channel_id}\n"
                    f"Video ID: {video_id}\n"
                    f"URL: {video_url}\n\n"
                    f"상태: {status_msg}"
                )
                self.signals.upload_finished.emit(message)
            else:
                self.signals.error.emit("유튜브 업로드 실패")
                
        except Exception as e:
            self.signals.error.emit(f"유튜브 업로드 오류: {str(e)}")
        finally:
            self.progress_bar.setVisible(False)

    def handle_upload_finished(self, message):
        """Handle upload completion in main thread."""
        QMessageBox.information(self, "업로드 완료", message)
    
    def generation_error(self, error_message):
        """Handle generation error."""
        self.progress_bar.setVisible(False)
        self.generate_btn.setEnabled(True)
        self.progress_label.setText("오류 발생")
        
        QMessageBox.critical(
            self,
            "오류",
            f"영상 생성 중 오류가 발생했습니다:\n\n{error_message}"
        )


def main():
    """Main entry point."""
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    
    window = ShortsFactoryGUI()
    window.show()
    
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
