#!/usr/bin/env python3
"""随机分队器 - Random Team Balancer (Role-Based)
Supports three-position weights (Tank/DPS/Support) with role locking,
position-aware greedy balancing with T × 1.5 multiplier.
"""

import csv
import io
import json
import random
import sys
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

# ============================================================
#  Configuration
# ============================================================

APP_NAME = "⚔️ 随机分队器"
APP_VERSION = "2.0.0"
WINDOW_WIDTH = 960
WINDOW_HEIGHT = 740
WINDOW_MIN_WIDTH = 800
WINDOW_MIN_HEIGHT = 600

# T位权重倍率 — Tank has outsized impact on team performance
T_MULTIPLIER = 1.5

# Role configs per team size: {role: count_per_team}
ROLE_CONFIGS = {
    4: {"T": 1, "DPS": 2, "S": 1},
    5: {"T": 1, "DPS": 2, "S": 2},
    6: {"T": 2, "DPS": 2, "S": 2},
}

ROLE_LABELS = {"T": "🛡️ 重装", "DPS": "⚔️ 输出", "S": "💉 辅助"}
ROLE_ICONS = {"T": "🛡️", "DPS": "⚔️", "S": "💉"}
ROLE_WEIGHT_KEYS = {"T": "t", "DPS": "d", "S": "s"}

# Color scheme — dark gaming theme
COLORS = {
    "bg_dark": "#0a0a0f",
    "bg_surface": "#12121a",
    "bg_elevated": "#1a1a2e",
    "accent_gold": "#f0c040",
    "accent_cyan": "#00e5ff",
    "accent_red": "#ff4466",
    "accent_green": "#44ee88",
    "accent_purple": "#b44dff",
    "accent_orange": "#ff8c42",
    "text_primary": "#e8e8f0",
    "text_secondary": "#8888a0",
    "text_dim": "#555568",
    "border": "#2a2a3a",
}

# Data file — stored next to the script/exe
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent
DATA_FILE = APP_DIR / "players.json"

# ============================================================
#  Data Migration — upgrade old single-weight format
# ============================================================

def migrate_player(player: dict) -> dict:
    """Convert old format {"weight": N} → new format {t, d, s, locked_role}."""
    if "weight" in player and "t" not in player:
        w = player.pop("weight")
        player["t"] = w
        player["d"] = w
        player["s"] = w
        player["locked_role"] = None
    # Ensure all fields exist
    player.setdefault("t", 5)
    player.setdefault("d", 5)
    player.setdefault("s", 5)
    player.setdefault("locked_role", None)
    return player


def get_avg_weight(p: dict) -> float:
    """Average of three position weights (for flex balancing)."""
    return (p["t"] + p["d"] + p["s"]) / 3

# ============================================================
#  Data Manager
# ============================================================

class DataManager:
    """Handles loading/saving player data to a JSON file."""

    @staticmethod
    def load() -> list[dict]:
        if DATA_FILE.exists():
            try:
                with open(DATA_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    return [migrate_player(p) for p in data]
            except (json.JSONDecodeError, OSError):
                pass
        return []

    @staticmethod
    def save(players: list[dict]) -> None:
        try:
            with open(DATA_FILE, "w", encoding="utf-8") as f:
                json.dump(players, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    @staticmethod
    def export_csv(filepath: str) -> int:
        """Export players to CSV. Returns count of exported players."""
        players = DataManager.load()
        with open(filepath, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["name", "t", "d", "s", "locked_role"])
            for p in players:
                writer.writerow([
                    p["name"],
                    p["t"],
                    p["d"],
                    p["s"],
                    p.get("locked_role") or "",
                ])
        return len(players)

    @staticmethod
    def import_csv(filepath: str) -> tuple[int, int, list[str]]:
        """Import players from CSV.
        Returns (added_count, skipped_count, error_messages).
        """
        players = DataManager.load()
        existing_names = {p["name"] for p in players}
        added = 0
        skipped = 0
        errors = []

        try:
            with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                # Normalize header names (strip whitespace, lowercase)
                first_row = True
                for row in reader:
                    if first_row:
                        # Check required columns
                        required = ["name"]
                        missing = [c for c in required if c not in row and c.strip() not in row]
                        if missing:
                            errors.append(f"CSV 缺少必要列: {', '.join(missing)}")
                            break
                        first_row = False

                    name = (row.get("name") or row.get("Name") or row.get("NAME") or "").strip()
                    if not name:
                        skipped += 1
                        continue
                    if len(name) > 20:
                        errors.append(f"名称过长已截断: {name}")
                        name = name[:20]

                    if name in existing_names:
                        skipped += 1
                        errors.append(f"重复跳过: {name}")
                        continue

                    # Parse weights with defaults
                    def _parse_w(key: str, default: int = 5) -> int:
                        try:
                            val = int(float((row.get(key) or row.get(key.upper()) or default)))
                            return max(1, min(8, val))
                        except (ValueError, TypeError):
                            return default

                    # Parse locked_role
                    lock_raw = (row.get("locked_role") or row.get("locked_role") or "").strip().upper()
                    lock_map = {"T": "T", "DPS": "DPS", "S": "S", "D": "DPS"}
                    locked_role = lock_map.get(lock_raw) if lock_raw in lock_map else None

                    player = {
                        "id": generate_id(),
                        "name": name,
                        "t": _parse_w("t"),
                        "d": _parse_w("d"),
                        "s": _parse_w("s"),
                        "locked_role": locked_role,
                    }
                    players.append(player)
                    existing_names.add(name)
                    added += 1

        except (OSError, UnicodeDecodeError) as e:
            errors.append(f"读取文件失败: {e}")
            return 0, 0, errors

        if added > 0:
            DataManager.save(players)

        return added, skipped, errors

# ============================================================
#  Balancing Algorithms
# ============================================================

def fisher_yates_shuffle(items: list) -> list:
    for i in range(len(items) - 1, 0, -1):
        j = random.randrange(i + 1)
        items[i], items[j] = items[j], items[i]
    return items


def greedy_partition(players: list[dict], weight_key: str, multiplier: float = 1.0) -> tuple[list[dict], list[dict]]:
    """Greedy partition: always assign strongest to the weaker team.
    Players get a mutable 'assigned_role' field set on them."""
    shuffled = fisher_yates_shuffle(players[:])
    sorted_players = sorted(shuffled, key=lambda p: p[weight_key] * multiplier, reverse=True)

    team_a, team_b = [], []
    sum_a, sum_b = 0.0, 0.0

    for p in sorted_players:
        w = p[weight_key] * multiplier
        if sum_a <= sum_b:
            team_a.append(p)
            sum_a += w
        else:
            team_b.append(p)
            sum_b += w

    return team_a, team_b


def balance_random(players: list[dict], team_size: int) -> tuple[list[dict], list[dict]]:
    """Pure random split — ignore roles entirely."""
    shuffled = fisher_yates_shuffle(players[:])
    mid = len(shuffled) // 2
    return shuffled[:mid], shuffled[mid:]


def balance_weighted_with_roles(players: list[dict], team_size: int) -> tuple[list[dict], list[dict], str | None]:
    """
    Position-aware weighted balancing.

    Phases:
      1. Classify players by locked_role
      2. Handle over/under subscription for each role
      3. Fill T slots from flex (prioritize high t_weight), balance with T × 1.5
      4. Fill DPS slots from remaining flex (prioritize high d_weight), balance with d_weight
      5. Fill Support slots from remaining flex, balance with s_weight
      6. Final swap-check for size constraint

    Returns (team_a, team_b, error_message).
    """
    T_MULT = T_MULTIPLIER
    cfg = ROLE_CONFIGS[team_size]
    need_t = cfg["T"] * 2
    need_d = cfg["DPS"] * 2
    need_s = cfg["S"] * 2
    total_needed = need_t + need_d + need_s

    # Deep copy to avoid mutating originals — we'll add 'assigned_role' field
    players = [{**p} for p in players]

    # --- Step 1: Classify ---
    t_locked = [p for p in players if p.get("locked_role") == "T"]
    d_locked = [p for p in players if p.get("locked_role") == "DPS"]
    s_locked = [p for p in players if p.get("locked_role") == "S"]
    flex_pool = [p for p in players if p.get("locked_role") is None]

    # --- Step 2: Handle over-subscription (too many locked for a role) ---
    overflow = []
    if len(t_locked) > need_t:
        t_locked.sort(key=lambda p: p["t"], reverse=True)
        overflow = t_locked[need_t:]
        t_locked = t_locked[:need_t]
    if len(d_locked) > need_d:
        d_locked.sort(key=lambda p: p["d"], reverse=True)
        overflow += d_locked[need_d:]
        d_locked = d_locked[:need_d]
    if len(s_locked) > need_s:
        s_locked.sort(key=lambda p: p["s"], reverse=True)
        overflow += s_locked[need_s:]
        s_locked = s_locked[:need_s]
    flex_pool += overflow

    # --- Step 3: Fill T slots ---
    t_candidates = list(t_locked)
    if len(t_candidates) < need_t:
        # Sort flex by t_weight * T_MULT to find the best tank players
        flex_pool.sort(key=lambda p: p["t"] * T_MULT, reverse=True)
        taken = flex_pool[:need_t - len(t_candidates)]
        flex_pool = flex_pool[need_t - len(t_candidates):]
        t_candidates += taken

    if len(t_candidates) < need_t:
        return [], [], f"可担任T位的玩家不足（需要{need_t}人，仅有{len(t_candidates)}人）"

    # --- Step 4: Fill DPS slots ---
    d_candidates = list(d_locked)
    if len(d_candidates) < need_d:
        flex_pool.sort(key=lambda p: p["d"], reverse=True)
        taken = flex_pool[:need_d - len(d_candidates)]
        flex_pool = flex_pool[need_d - len(d_candidates):]
        d_candidates += taken

    if len(d_candidates) < need_d:
        return [], [], f"可担任输出位的玩家不足（需要{need_d}人，仅有{len(d_candidates)}人）"

    # --- Step 5: Fill Support slots ---
    s_candidates = list(s_locked) + flex_pool  # Everyone left plays support
    if len(s_candidates) < need_s:
        return [], [], f"可担任辅助位的玩家不足（需要{need_s}人，仅有{len(s_candidates)}人）"

    # Trim to exact needed count
    s_candidates.sort(key=lambda p: p["s"], reverse=True)
    s_candidates = s_candidates[:need_s]

    # --- Step 6: Partition each role group greedily ---
    team_a, team_b = [], []

    # T partition (with T × 1.5 multiplier)
    ta_t, tb_t = greedy_partition(t_candidates, "t", T_MULT)
    for p in ta_t:
        p["assigned_role"] = "T"
    for p in tb_t:
        p["assigned_role"] = "T"
    team_a += ta_t
    team_b += tb_t

    # DPS partition
    ta_d, tb_d = greedy_partition(d_candidates, "d", 1.0)
    for p in ta_d:
        p["assigned_role"] = "DPS"
    for p in tb_d:
        p["assigned_role"] = "DPS"
    team_a += ta_d
    team_b += tb_d

    # Support partition
    ta_s, tb_s = greedy_partition(s_candidates, "s", 1.0)
    for p in ta_s:
        p["assigned_role"] = "S"
    for p in tb_s:
        p["assigned_role"] = "S"
    team_a += ta_s
    team_b += tb_s

    # --- Step 7: Size sanity check ---
    if len(team_a) != len(team_b):
        return balance_random(players, team_size), None

    return team_a, team_b, None


def balance_weighted_flex(players: list[dict], team_size: int) -> tuple[list[dict], list[dict]]:
    """Fallback weighted mode: uses average weight for flexible balancing."""
    shuffled = fisher_yates_shuffle(players[:])
    sorted_players = sorted(shuffled, key=get_avg_weight, reverse=True)

    team_a, team_b = [], []
    sum_a, sum_b = 0.0, 0.0

    for p in sorted_players:
        w = get_avg_weight(p)
        if sum_a <= sum_b:
            team_a.append({**p, "assigned_role": None})
            sum_a += w
        else:
            team_b.append({**p, "assigned_role": None})
            sum_b += w

    return team_a, team_b

# ============================================================
#  ID Generator
# ============================================================

def generate_id() -> str:
    import time
    stamp = int(time.time() * 1000)
    rand = random.randint(1000, 9999)
    return f"{stamp:x}{rand}"

# ============================================================
#  Toast Notification
# ============================================================

class Toast:
    """Floating notification that auto-dismisses."""

    def __init__(self, master, message: str, kind: str = "info"):
        colors_map = {
            "success": COLORS["accent_green"],
            "error": COLORS["accent_red"],
            "info": COLORS["accent_cyan"],
        }
        fg = colors_map.get(kind, COLORS["accent_cyan"])

        self.frame = ctk.CTkFrame(
            master,
            fg_color=COLORS["bg_elevated"],
            border_color=fg,
            border_width=1,
            corner_radius=8,
        )
        self.frame.place(relx=0.5, y=-60, anchor="n")

        self.label = ctk.CTkLabel(
            self.frame,
            text=message,
            font=ctk.CTkFont(size=13),
            text_color=fg,
        )
        self.label.pack(padx=20, pady=10)
        self._animate_in()

    def _animate_in(self):
        def step(y=0.0):
            if y < 1.0:
                y = min(y + 0.08, 1.0)
                self.frame.place_configure(relx=0.5, y=20 + int((1 - y) * 40), anchor="n")
                self.frame.after(8, lambda: step(y))
            else:
                self.frame.after(2000, self._animate_out)
        step()

    def _animate_out(self):
        self.frame.destroy()

# ============================================================
#  Role Lock Dropdown (reusable)
# ============================================================

def create_role_lock_menu(master, current_value: str | None, callback) -> ctk.CTkOptionMenu:
    """Create a role lock dropdown with (不锁 / T / DPS / S) options."""
    options = ["不锁", "🛡️ T", "⚔️ DPS", "💉 S"]
    value_map = {"不锁": None, "🛡️ T": "T", "⚔️ DPS": "DPS", "💉 S": "S"}
    reverse_map = {None: "不锁", "T": "🛡️ T", "DPS": "⚔️ DPS", "S": "💉 S"}

    var = ctk.StringVar(value=reverse_map.get(current_value, "不锁"))

    menu = ctk.CTkOptionMenu(
        master,
        values=options,
        variable=var,
        font=ctk.CTkFont(size=12),
        fg_color=COLORS["bg_elevated"],
        button_color=COLORS["accent_gold"],
        button_hover_color=COLORS["accent_cyan"],
        text_color=COLORS["text_primary"],
        dropdown_fg_color=COLORS["bg_elevated"],
        dropdown_text_color=COLORS["text_primary"],
        dropdown_hover_color=COLORS["border"],
        width=100,
        height=30,
        command=lambda v: callback(value_map.get(v)),
    )
    return menu

# ============================================================
#  Player Management View
# ============================================================

class PlayerManageView(ctk.CTkFrame):
    """View 1: Add, edit, delete players with three position weights."""

    def __init__(self, master, on_players_changed):
        super().__init__(master, fg_color="transparent")
        self.on_players_changed = on_players_changed
        self.editing_id: str | None = None

        self._build_ui()

    def _build_ui(self):
        # --- Add / Edit Form ---
        form_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_surface"], corner_radius=12)
        form_frame.pack(fill="x", padx=10, pady=(10, 5))

        ctk.CTkLabel(
            form_frame,
            text="添加 / 编辑玩家",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=COLORS["text_primary"],
        ).pack(padx=16, pady=(12, 4), anchor="w")

        # Name row
        name_row = ctk.CTkFrame(form_frame, fg_color="transparent")
        name_row.pack(fill="x", padx=16, pady=(0, 8))

        ctk.CTkLabel(
            name_row,
            text="玩家名称",
            font=ctk.CTkFont(size=13),
            text_color=COLORS["text_secondary"],
            width=80,
        ).pack(side="left")

        self.name_entry = ctk.CTkEntry(
            name_row,
            placeholder_text="输入玩家 ID / 昵称",
            width=220,
            height=34,
            font=ctk.CTkFont(size=14),
            fg_color=COLORS["bg_elevated"],
            border_color=COLORS["border"],
        )
        self.name_entry.pack(side="left", padx=(0, 0))

        # Three position weight sliders
        self.sliders: dict[str, tuple[ctk.CTkSlider, ctk.CTkLabel]] = {}
        slider_configs = [
            ("t", "🛡️ 重装", COLORS["accent_orange"]),
            ("d", "⚔️ 输出", COLORS["accent_red"]),
            ("s", "💉 辅助", COLORS["accent_cyan"]),
        ]

        for key, label_text, color in slider_configs:
            row = ctk.CTkFrame(form_frame, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=2)

            ctk.CTkLabel(
                row,
                text=label_text,
                font=ctk.CTkFont(size=13),
                text_color=COLORS["text_secondary"],
                width=80,
            ).pack(side="left")

            val_label = ctk.CTkLabel(
                row,
                text="5",
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color=color,
                width=24,
            )
            val_label.pack(side="left", padx=(0, 4))

            slider = ctk.CTkSlider(
                row,
                from_=1,
                to=8,
                number_of_steps=7,
                width=160,
                height=16,
                command=lambda v, lbl=val_label, c=color: self._on_slider_change(v, lbl, c),
                progress_color=color,
                button_color=color,
                button_hover_color=COLORS["accent_gold"],
            )
            slider.set(5)
            slider.pack(side="left")

            # Weight label hint
            ctk.CTkLabel(
                row,
                text="1=青铜  2=白银  3=黄金  4=铂金  5=钻石  6=大师  7=宗师  8=英杰",
                font=ctk.CTkFont(size=10),
                text_color=COLORS["text_dim"],
            ).pack(side="left", padx=(8, 0))

            self.sliders[key] = (slider, val_label)

        # Role lock + action buttons row
        action_row = ctk.CTkFrame(form_frame, fg_color="transparent")
        action_row.pack(fill="x", padx=16, pady=(8, 12))

        ctk.CTkLabel(
            action_row,
            text="固定位置",
            font=ctk.CTkFont(size=13),
            text_color=COLORS["text_secondary"],
            width=80,
        ).pack(side="left")

        self.lock_var = ctk.StringVar(value="不锁")
        self.lock_menu = ctk.CTkOptionMenu(
            action_row,
            values=["不锁", "🛡️ T", "⚔️ DPS", "💉 S"],
            variable=self.lock_var,
            font=ctk.CTkFont(size=13),
            fg_color=COLORS["bg_elevated"],
            button_color=COLORS["accent_gold"],
            button_hover_color=COLORS["accent_cyan"],
            text_color=COLORS["text_primary"],
            dropdown_fg_color=COLORS["bg_elevated"],
            dropdown_text_color=COLORS["text_primary"],
            dropdown_hover_color=COLORS["border"],
            width=100,
            height=30,
        )
        self.lock_menu.pack(side="left", padx=(0, 16))

        self.add_btn = ctk.CTkButton(
            action_row,
            text="➕ 添加",
            width=80,
            height=34,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=COLORS["accent_gold"],
            text_color="#000000",
            hover_color=COLORS["accent_cyan"],
            command=self._handle_add,
        )
        self.add_btn.pack(side="left", padx=(0, 6))

        self.cancel_btn = ctk.CTkButton(
            action_row,
            text="取消",
            width=60,
            height=34,
            font=ctk.CTkFont(size=13),
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["text_secondary"],
            hover_color=COLORS["border"],
            command=self._cancel_edit,
            state="disabled",
        )
        self.cancel_btn.pack(side="left")

        # --- Player List ---
        list_header = ctk.CTkFrame(self, fg_color="transparent")
        list_header.pack(fill="x", padx=16, pady=(8, 0))

        ctk.CTkLabel(
            list_header,
            text="已保存的玩家",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=COLORS["text_primary"],
        ).pack(side="left")

        self.count_label = ctk.CTkLabel(
            list_header,
            text="(0)",
            font=ctk.CTkFont(size=13),
            text_color=COLORS["text_dim"],
        )
        self.count_label.pack(side="left", padx=(6, 0))

        # Import / Export buttons
        ctk.CTkButton(
            list_header,
            text="📥 导入 CSV",
            width=80,
            height=26,
            font=ctk.CTkFont(size=11),
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["text_secondary"],
            hover_color=COLORS["border"],
            command=self._import_csv,
        ).pack(side="right", padx=(0, 6))

        ctk.CTkButton(
            list_header,
            text="📤 导出 CSV",
            width=80,
            height=26,
            font=ctk.CTkFont(size=11),
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["text_secondary"],
            hover_color=COLORS["border"],
            command=self._export_csv,
        ).pack(side="right", padx=(0, 4))

        self.scroll_frame = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS["bg_surface"],
            corner_radius=12,
        )
        self.scroll_frame.pack(fill="both", expand=True, padx=10, pady=(4, 10))

        self.empty_label = ctk.CTkLabel(
            self.scroll_frame,
            text="🎮\n还没有添加玩家\n在上方输入名称、设置三位置段位后点击添加",
            font=ctk.CTkFont(size=15),
            text_color=COLORS["text_dim"],
            justify="center",
        )
        self.empty_label.place(relx=0.5, rely=0.5, anchor="center")

    def _on_slider_change(self, value: float, label: ctk.CTkLabel, color: str):
        label.configure(text=str(int(value)))

    def _get_lock_value(self) -> str | None:
        v = self.lock_var.get()
        return {"不锁": None, "🛡️ T": "T", "⚔️ DPS": "DPS", "💉 S": "S"}.get(v)

    def _set_lock_value(self, val: str | None):
        rev = {None: "不锁", "T": "🛡️ T", "DPS": "⚔️ DPS", "S": "💉 S"}
        self.lock_var.set(rev.get(val, "不锁"))

    def _handle_add(self):
        name = self.name_entry.get().strip()
        if not name:
            self._toast("请输入玩家名称", "error")
            return
        if len(name) > 20:
            self._toast("名称不能超过 20 个字符", "error")
            return

        t = int(self.sliders["t"][0].get())
        d = int(self.sliders["d"][0].get())
        s = int(self.sliders["s"][0].get())
        locked = self._get_lock_value()

        players = DataManager.load()

        if self.editing_id:
            for p in players:
                if p["id"] == self.editing_id:
                    p["name"] = name
                    p["t"] = t
                    p["d"] = d
                    p["s"] = s
                    p["locked_role"] = locked
                    break
            self._toast(f"已更新: {name}", "success")
        else:
            if any(p["name"] == name for p in players):
                self._toast("该玩家名称已存在", "error")
                return
            players.append({
                "id": generate_id(),
                "name": name,
                "t": t,
                "d": d,
                "s": s,
                "locked_role": locked,
            })
            self._toast(f"已添加: {name}", "success")

        DataManager.save(players)
        self._cancel_edit()
        self._refresh_list()

    def _cancel_edit(self):
        self.editing_id = None
        self.name_entry.delete(0, "end")
        for key in ("t", "d", "s"):
            self.sliders[key][0].set(5)
            self.sliders[key][1].configure(text="5")
        self._set_lock_value(None)
        self.add_btn.configure(text="➕ 添加")
        self.cancel_btn.configure(state="disabled")

    def start_edit(self, player_id: str):
        players = DataManager.load()
        player = next((p for p in players if p["id"] == player_id), None)
        if not player:
            return

        self.editing_id = player_id
        self.name_entry.delete(0, "end")
        self.name_entry.insert(0, player["name"])
        for key in ("t", "d", "s"):
            self.sliders[key][0].set(player[key])
            self.sliders[key][1].configure(text=str(player[key]))
        self._set_lock_value(player.get("locked_role"))
        self.add_btn.configure(text="💾 保存")
        self.cancel_btn.configure(state="normal")

    def delete_player(self, player_id: str):
        players = DataManager.load()
        players = [p for p in players if p["id"] != player_id]
        DataManager.save(players)
        self._refresh_list()
        self._toast("玩家已删除", "info")

    def _refresh_list(self):
        for widget in self.scroll_frame.winfo_children():
            widget.destroy()

        players = DataManager.load()
        self.count_label.configure(text=f"({len(players)})")

        if not players:
            self.empty_label = ctk.CTkLabel(
                self.scroll_frame,
                text="🎮\n还没有添加玩家\n在上方输入名称、设置三位置段位后点击添加",
                font=ctk.CTkFont(size=15),
                text_color=COLORS["text_dim"],
                justify="center",
            )
            self.empty_label.place(relx=0.5, rely=0.5, anchor="center")
        else:
            for i, p in enumerate(players):
                self._create_player_row(p, i)
            self.scroll_frame._parent_canvas.yview_moveto(0)

        if self.on_players_changed:
            self.on_players_changed()

    def _create_player_row(self, player: dict, index: int):
        row = ctk.CTkFrame(
            self.scroll_frame,
            fg_color=COLORS["bg_elevated"] if index % 2 == 0 else COLORS["bg_surface"],
            corner_radius=0,
            height=44,
        )
        row.pack(fill="x", padx=2, pady=1)
        row.pack_propagate(False)

        # Index
        ctk.CTkLabel(
            row,
            text=f"#{index + 1}",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["text_dim"],
            width=32,
        ).pack(side="left", padx=(8, 0))

        # Name
        ctk.CTkLabel(
            row,
            text=player["name"],
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=COLORS["text_primary"],
            width=100,
            anchor="w",
        ).pack(side="left", padx=(4, 0))

        # Three weight badges
        for key, icon, color in [
            ("t", "🛡️", COLORS["accent_orange"]),
            ("d", "⚔️", COLORS["accent_red"]),
            ("s", "💉", COLORS["accent_cyan"]),
        ]:
            badge = ctk.CTkFrame(row, fg_color=COLORS["bg_dark"], corner_radius=4)
            badge.pack(side="left", padx=(6, 0), pady=10)
            ctk.CTkLabel(
                badge,
                text=f"{icon}{player[key]}",
                font=ctk.CTkFont(size=11),
                text_color=color,
            ).pack(padx=4, pady=1)

        # Lock badge
        lock = player.get("locked_role")
        if lock:
            lock_badge = ctk.CTkFrame(row, fg_color=COLORS["accent_gold"], corner_radius=4)
            lock_badge.pack(side="left", padx=(6, 0), pady=10)
            ctk.CTkLabel(
                lock_badge,
                text=f"🔒 {lock}",
                font=ctk.CTkFont(size=10, weight="bold"),
                text_color="#000000",
            ).pack(padx=4, pady=1)

        # Spacer
        ctk.CTkFrame(row, fg_color="transparent").pack(side="left", fill="x", expand=True)

        # Edit button
        ctk.CTkButton(
            row,
            text="✏️",
            width=34,
            height=28,
            font=ctk.CTkFont(size=12),
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["accent_cyan"],
            hover_color=COLORS["border"],
            command=lambda pid=player["id"]: self.start_edit(pid),
        ).pack(side="right", padx=(0, 2))

        # Delete button
        ctk.CTkButton(
            row,
            text="🗑️",
            width=34,
            height=28,
            font=ctk.CTkFont(size=12),
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["accent_red"],
            hover_color="#552233",
            command=lambda pid=player["id"]: self.delete_player(pid),
        ).pack(side="right", padx=(0, 8))

    def _export_csv(self):
        """Export players to a CSV file."""
        filepath = filedialog.asksaveasfilename(
            title="导出玩家列表",
            defaultextension=".csv",
            filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")],
            initialfile="players.csv",
        )
        if not filepath:
            return
        try:
            count = DataManager.export_csv(filepath)
            self._toast(f"已导出 {count} 名玩家到 CSV", "success")
        except Exception as e:
            self._toast(f"导出失败: {e}", "error")

    def _import_csv(self):
        """Import players from a CSV file."""
        filepath = filedialog.askopenfilename(
            title="导入玩家列表",
            filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")],
        )
        if not filepath:
            return
        try:
            added, skipped, errors = DataManager.import_csv(filepath)
            msg = f"导入完成: 新增 {added} 人"
            if skipped > 0:
                msg += f", 跳过 {skipped} 人"
            if errors:
                detail = "; ".join(errors[:3])
                if len(errors) > 3:
                    detail += f" ...等 {len(errors)} 条"
                msg += f"\n({detail})"
            self._toast(msg, "success" if added > 0 else "info")
            self._refresh_list()
        except Exception as e:
            self._toast(f"导入失败: {e}", "error")

    def _toast(self, message: str, kind: str = "info"):
        Toast(self.winfo_toplevel(), message, kind)

    def refresh(self):
        self._refresh_list()

# ============================================================
#  Team Build View
# ============================================================

class TeamBuildView(ctk.CTkFrame):
    """View 2: Select players, team size, mode; configure role locks."""

    def __init__(self, master, on_balance):
        super().__init__(master, fg_color="transparent")
        self.on_balance = on_balance

        self.team_size = ctk.IntVar(value=5)
        self.mode = ctk.StringVar(value="weighted")
        self.player_check_vars: dict[str, ctk.BooleanVar] = {}
        self.player_lock_vars: dict[str, ctk.StringVar] = {}  # player_id → StringVar for lock dropdown

        self._build_ui()

    def _build_ui(self):
        # --- Team size selector ---
        size_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_surface"], corner_radius=12)
        size_frame.pack(fill="x", padx=10, pady=(10, 6))

        ctk.CTkLabel(
            size_frame,
            text="队伍规模",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=COLORS["text_primary"],
        ).pack(padx=16, pady=(12, 4), anchor="w")

        sizes_row = ctk.CTkFrame(size_frame, fg_color="transparent")
        sizes_row.pack(fill="x", padx=16, pady=(0, 12))

        for size, label, desc in [
            (4, "4v4", "1T + 2DPS + 1S"),
            (5, "5v5", "1T + 2DPS + 2S"),
            (6, "6v6", "2T + 2DPS + 2S"),
        ]:
            container = ctk.CTkFrame(sizes_row, fg_color="transparent")
            container.pack(side="left", padx=(0, 20))
            ctk.CTkRadioButton(
                container,
                text=label,
                variable=self.team_size,
                value=size,
                font=ctk.CTkFont(size=15, weight="bold"),
                fg_color=COLORS["accent_gold"],
                hover_color=COLORS["accent_cyan"],
                text_color=COLORS["text_primary"],
                command=self._on_settings_changed,
            ).pack(side="left")
            ctk.CTkLabel(
                container,
                text=desc,
                font=ctk.CTkFont(size=10),
                text_color=COLORS["text_dim"],
            ).pack(side="left", padx=(4, 0))

        # --- Mode selector ---
        mode_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_surface"], corner_radius=12)
        mode_frame.pack(fill="x", padx=10, pady=(0, 6))

        ctk.CTkLabel(
            mode_frame,
            text="分队模式",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=COLORS["text_primary"],
        ).pack(padx=16, pady=(12, 4), anchor="w")

        modes_row = ctk.CTkFrame(mode_frame, fg_color="transparent")
        modes_row.pack(fill="x", padx=16, pady=(0, 12))

        ctk.CTkRadioButton(
            modes_row,
            text="⚖️ 权重模式 — 按位置段位平衡（推荐）",
            variable=self.mode,
            value="weighted",
            font=ctk.CTkFont(size=13),
            fg_color=COLORS["accent_gold"],
            hover_color=COLORS["accent_gold"],
            text_color=COLORS["text_primary"],
            command=self._on_settings_changed,
        ).pack(side="left", padx=(0, 20))

        ctk.CTkRadioButton(
            modes_row,
            text="🎲 随机模式 — 完全随机分配",
            variable=self.mode,
            value="random",
            font=ctk.CTkFont(size=13),
            fg_color=COLORS["accent_cyan"],
            hover_color=COLORS["accent_cyan"],
            text_color=COLORS["text_primary"],
            command=self._on_settings_changed,
        ).pack(side="left")

        # --- Filter bar ---
        filter_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_surface"], corner_radius=10)
        filter_frame.pack(fill="x", padx=10, pady=(6, 4))

        filter_inner = ctk.CTkFrame(filter_frame, fg_color="transparent")
        filter_inner.pack(fill="x", padx=12, pady=8)

        # Search entry
        ctk.CTkLabel(
            filter_inner,
            text="🔍",
            font=ctk.CTkFont(size=14),
        ).pack(side="left", padx=(0, 4))

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._refresh_checklist())
        self.search_entry = ctk.CTkEntry(
            filter_inner,
            placeholder_text="搜索玩家名称...",
            textvariable=self.search_var,
            width=160,
            height=30,
            font=ctk.CTkFont(size=13),
            fg_color=COLORS["bg_elevated"],
            border_color=COLORS["border"],
        )
        self.search_entry.pack(side="left", padx=(0, 12))

        # Separator
        ctk.CTkFrame(filter_inner, fg_color=COLORS["border"], width=1, height=20).pack(side="left", padx=(0, 12))

        # Sort by dropdown
        ctk.CTkLabel(
            filter_inner,
            text="排序:",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["text_secondary"],
        ).pack(side="left", padx=(0, 4))

        self.sort_by_var = ctk.StringVar(value="综合")
        sort_menu = ctk.CTkOptionMenu(
            filter_inner,
            values=["综合", "🛡️ T位", "⚔️ 输出", "💉 辅助"],
            variable=self.sort_by_var,
            font=ctk.CTkFont(size=12),
            fg_color=COLORS["bg_elevated"],
            button_color=COLORS["accent_gold"],
            button_hover_color=COLORS["accent_cyan"],
            text_color=COLORS["text_primary"],
            dropdown_fg_color=COLORS["bg_elevated"],
            dropdown_text_color=COLORS["text_primary"],
            dropdown_hover_color=COLORS["border"],
            width=90,
            height=28,
            command=lambda _: self._refresh_checklist(),
        )
        sort_menu.pack(side="left", padx=(0, 8))

        # Sort order toggle
        self.sort_desc = ctk.BooleanVar(value=True)
        self.sort_btn = ctk.CTkButton(
            filter_inner,
            text="↓ 高→低",
            width=70,
            height=28,
            font=ctk.CTkFont(size=11),
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["text_secondary"],
            hover_color=COLORS["border"],
            command=self._toggle_sort_order,
        )
        self.sort_btn.pack(side="left", padx=(0, 12))

        # Separator
        ctk.CTkFrame(filter_inner, fg_color=COLORS["border"], width=1, height=20).pack(side="left", padx=(0, 12))

        # Role filter dropdown
        ctk.CTkLabel(
            filter_inner,
            text="位置:",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["text_secondary"],
        ).pack(side="left", padx=(0, 4))

        self.role_filter_var = ctk.StringVar(value="全部")
        role_filter_menu = ctk.CTkOptionMenu(
            filter_inner,
            values=["全部", "🛡️ T", "⚔️ DPS", "💉 辅助", "🎯 灵活"],
            variable=self.role_filter_var,
            font=ctk.CTkFont(size=12),
            fg_color=COLORS["bg_elevated"],
            button_color=COLORS["accent_gold"],
            button_hover_color=COLORS["accent_cyan"],
            text_color=COLORS["text_primary"],
            dropdown_fg_color=COLORS["bg_elevated"],
            dropdown_text_color=COLORS["text_primary"],
            dropdown_hover_color=COLORS["border"],
            width=90,
            height=28,
            command=lambda _: self._refresh_checklist(),
        )
        role_filter_menu.pack(side="left", padx=(0, 0))

        # --- Player selection header ---
        select_header = ctk.CTkFrame(self, fg_color="transparent")
        select_header.pack(fill="x", padx=16, pady=(6, 2))

        ctk.CTkLabel(
            select_header,
            text="选择参战玩家",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=COLORS["text_primary"],
        ).pack(side="left")

        self.selected_count_label = ctk.CTkLabel(
            select_header,
            text="已选: 0 / 10",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=COLORS["accent_cyan"],
        )
        self.selected_count_label.pack(side="right", padx=(0, 8))

        # --- Role needs hint ---
        self.role_hint_label = ctk.CTkLabel(
            self,
            text="角色需求: 🛡️×2  ⚔️×4  💉×4",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["text_dim"],
        )
        self.role_hint_label.pack(padx=16, pady=(0, 4), anchor="w")

        # Toggle row
        toggle_row = ctk.CTkFrame(self, fg_color="transparent")
        toggle_row.pack(fill="x", padx=16, pady=(0, 4))

        ctk.CTkButton(
            toggle_row,
            text="全选",
            width=60,
            height=26,
            font=ctk.CTkFont(size=12),
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["text_secondary"],
            hover_color=COLORS["border"],
            command=self._select_all,
        ).pack(side="left", padx=(0, 4))

        ctk.CTkButton(
            toggle_row,
            text="取消全选",
            width=60,
            height=26,
            font=ctk.CTkFont(size=12),
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["text_secondary"],
            hover_color=COLORS["border"],
            command=self._deselect_all,
        ).pack(side="left")

        # Scrollable checklist
        self.scroll_frame = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS["bg_surface"],
            corner_radius=12,
        )
        self.scroll_frame.pack(fill="both", expand=True, padx=10, pady=(2, 10))

        self.empty_label = ctk.CTkLabel(
            self.scroll_frame,
            text="📋\n还没有玩家，请先去「玩家管理」添加玩家",
            font=ctk.CTkFont(size=15),
            text_color=COLORS["text_dim"],
            justify="center",
        )
        self.empty_label.place(relx=0.5, rely=0.5, anchor="center")

        # Start button
        self.start_btn = ctk.CTkButton(
            self,
            text="⚡ 开始分队",
            width=240,
            height=48,
            font=ctk.CTkFont(size=18, weight="bold"),
            fg_color=COLORS["accent_gold"],
            text_color="#000000",
            hover_color=COLORS["accent_cyan"],
            command=self._start_balance,
            state="disabled",
        )
        self.start_btn.pack(pady=(0, 16))

    def _on_settings_changed(self):
        self._refresh_checklist()
        self._update_start_button()

    def _get_role_requirements(self) -> dict:
        cfg = ROLE_CONFIGS[self.team_size.get()]
        return {role: count * 2 for role, count in cfg.items()}

    def _get_filtered_players(self) -> list[dict]:
        """Apply search, sort, and role filters to the player list."""
        players = DataManager.load()

        # --- Search filter ---
        search_text = self.search_var.get().strip().lower() if hasattr(self, 'search_var') else ""
        if search_text:
            players = [p for p in players if search_text in p["name"].lower()]

        # --- Role filter ---
        role_filter = self.role_filter_var.get() if hasattr(self, 'role_filter_var') else "全部"
        role_map = {"🛡️ T": "T", "⚔️ DPS": "DPS", "💉 辅助": "S", "🎯 灵活": None}
        if role_filter in role_map:
            target_lock = role_map[role_filter]
            if target_lock is None:
                players = [p for p in players if p.get("locked_role") is None]
            else:
                players = [p for p in players if p.get("locked_role") == target_lock]

        # --- Sort ---
        sort_by = self.sort_by_var.get() if hasattr(self, 'sort_by_var') else "综合"
        desc = self.sort_desc.get() if hasattr(self, 'sort_desc') else True
        key_map = {
            "综合": lambda p: (p["t"] + p["d"] + p["s"]) / 3,
            "🛡️ T位": lambda p: p["t"],
            "⚔️ 输出": lambda p: p["d"],
            "💉 辅助": lambda p: p["s"],
        }
        sort_key = key_map.get(sort_by, key_map["综合"])
        players.sort(key=sort_key, reverse=desc)

        return players

    def _toggle_sort_order(self):
        self.sort_desc.set(not self.sort_desc.get())
        self.sort_btn.configure(
            text="↓ 高→低" if self.sort_desc.get() else "↑ 低→高"
        )
        self._refresh_checklist()

    def _refresh_checklist(self):
        for widget in self.scroll_frame.winfo_children():
            widget.destroy()

        all_players = DataManager.load()
        if not all_players:
            self.empty_label = ctk.CTkLabel(
                self.scroll_frame,
                text="📋\n还没有玩家，请先去「玩家管理」添加玩家",
                font=ctk.CTkFont(size=15),
                text_color=COLORS["text_dim"],
                justify="center",
            )
            self.empty_label.place(relx=0.5, rely=0.5, anchor="center")
            self.player_check_vars.clear()
            self.player_lock_vars.clear()
            self._update_selected_count()
            return

        # Sync check vars with ALL players (unfiltered)
        new_check_vars = {}
        new_lock_vars = {}
        for p in all_players:
            pid = p["id"]
            if pid in self.player_check_vars:
                new_check_vars[pid] = self.player_check_vars[pid]
            else:
                var = ctk.BooleanVar(value=False)
                var.trace_add("write", lambda *_: self._update_selected_count())
                new_check_vars[pid] = var

            if pid in self.player_lock_vars:
                new_lock_vars[pid] = self.player_lock_vars[pid]
            else:
                lock_val = p.get("locked_role")
                rev = {None: "不锁", "T": "🛡️ T", "DPS": "⚔️ DPS", "S": "💉 S"}
                sv = ctk.StringVar(value=rev.get(lock_val, "不锁"))
                new_lock_vars[pid] = sv

        self.player_check_vars = new_check_vars
        self.player_lock_vars = new_lock_vars

        # Get filtered players for DISPLAY only
        display_players = self._get_filtered_players()

        # Show empty state if filter returns nothing
        if not display_players:
            self.empty_label = ctk.CTkLabel(
                self.scroll_frame,
                text="🔍\n没有匹配的玩家\n尝试调整搜索或筛选条件",
                font=ctk.CTkFont(size=15),
                text_color=COLORS["text_dim"],
                justify="center",
            )
            self.empty_label.place(relx=0.5, rely=0.5, anchor="center")
            self._update_selected_count()
            return

        # Create player cards in a 2-column grid (filtered)
        cols = 2
        for i, p in enumerate(display_players):
            row_idx = i // cols
            col_idx = i % cols

            card = ctk.CTkFrame(self.scroll_frame, fg_color=COLORS["bg_elevated"], corner_radius=8)
            card.grid(row=row_idx, column=col_idx, padx=4, pady=3, sticky="ew")

            # Checkbox
            cb = ctk.CTkCheckBox(
                card,
                text="",
                variable=self.player_check_vars[p["id"]],
                width=22,
                height=22,
                fg_color=COLORS["accent_gold"],
                hover_color=COLORS["accent_cyan"],
                border_color=COLORS["border"],
                checkbox_width=20,
                checkbox_height=20,
            )
            cb.pack(side="left", padx=(8, 2), pady=6)

            # Name + weight summary
            info_frame = ctk.CTkFrame(card, fg_color="transparent")
            info_frame.pack(side="left", padx=(2, 4), pady=4)

            ctk.CTkLabel(
                info_frame,
                text=p["name"],
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=COLORS["text_primary"],
            ).pack(anchor="w")

            ctk.CTkLabel(
                info_frame,
                text=f"🛡️{p['t']}  ⚔️{p['d']}  💉{p['s']}",
                font=ctk.CTkFont(size=10),
                text_color=COLORS["text_secondary"],
            ).pack(anchor="w")

            # Right side: lock dropdown
            right_frame = ctk.CTkFrame(card, fg_color="transparent")
            right_frame.pack(side="right", padx=(0, 6), pady=4)

            lock_menu = ctk.CTkOptionMenu(
                right_frame,
                values=["不锁", "🛡️ T", "⚔️ DPS", "💉 S"],
                variable=self.player_lock_vars[p["id"]],
                font=ctk.CTkFont(size=11),
                fg_color=COLORS["bg_dark"],
                button_color=COLORS["accent_gold"] if p.get("locked_role") else COLORS["bg_elevated"],
                button_hover_color=COLORS["accent_cyan"],
                text_color=COLORS["text_primary"],
                dropdown_fg_color=COLORS["bg_elevated"],
                dropdown_text_color=COLORS["text_primary"],
                dropdown_hover_color=COLORS["border"],
                width=86,
                height=26,
            )
            lock_menu.pack()

            self.scroll_frame.grid_columnconfigure(col_idx, weight=1)

        self._update_role_hint()
        self._update_selected_count()
        self._update_start_button()

    def _update_role_hint(self):
        req = self._get_role_requirements()
        hint = f"角色需求（两队合计）: 🛡️×{req['T']}  ⚔️×{req['DPS']}  💉×{req['S']}"
        self.role_hint_label.configure(text=hint)

    def _select_all(self):
        required = self.team_size.get() * 2
        players = DataManager.load()
        for i, p in enumerate(players):
            if p["id"] in self.player_check_vars:
                self.player_check_vars[p["id"]].set(i < required)

    def _deselect_all(self):
        for var in self.player_check_vars.values():
            var.set(False)

    def _update_selected_count(self, *_):
        count = sum(1 for v in self.player_check_vars.values() if v.get())
        required = self.team_size.get() * 2
        color = COLORS["accent_green"] if count == required else (
            COLORS["accent_red"] if count > required else COLORS["accent_cyan"]
        )
        self.selected_count_label.configure(
            text=f"已选: {count} / {required}",
            text_color=color,
        )
        self._update_start_button()

    def _update_start_button(self):
        count = sum(1 for v in self.player_check_vars.values() if v.get())
        required = self.team_size.get() * 2

        if count == required:
            self.start_btn.configure(state="normal", fg_color=COLORS["accent_gold"])
        else:
            self.start_btn.configure(state="disabled", fg_color=COLORS["text_dim"])

    def _get_lock_overrides(self) -> dict[str, str | None]:
        """Get per-player lock overrides from the build view dropdowns.
        Returns {player_id: locked_role | None}."""
        rev = {"不锁": None, "🛡️ T": "T", "⚔️ DPS": "DPS", "💉 S": "S"}
        overrides = {}
        for pid, sv in self.player_lock_vars.items():
            overrides[pid] = rev.get(sv.get())
        return overrides

    def _start_balance(self):
        count = sum(1 for v in self.player_check_vars.values() if v.get())
        required = self.team_size.get() * 2

        if count != required:
            self._toast(f"需要正好选择 {required} 名玩家 (当前: {count})", "error")
            return

        players = DataManager.load()
        selected_ids = [
            pid for pid, var in self.player_check_vars.items() if var.get()
        ]
        selected = [{**p} for p in players if p["id"] in selected_ids]

        # Apply lock overrides from build view
        lock_overrides = self._get_lock_overrides()
        for p in selected:
            if p["id"] in lock_overrides:
                p["locked_role"] = lock_overrides[p["id"]]

        team_size = self.team_size.get()
        mode = self.mode.get()

        if mode == "random":
            team_a, team_b = balance_random(selected, team_size)
            error = None
        else:
            team_a, team_b, error = balance_weighted_with_roles(selected, team_size)

        if error:
            self._toast(error, "error")
            return

        if self.on_balance:
            self.on_balance(team_a, team_b, mode)

    def _toast(self, message: str, kind: str = "info"):
        Toast(self.winfo_toplevel(), message, kind)

    def refresh(self):
        self._refresh_checklist()

# ============================================================
#  Result View
# ============================================================

class ResultView(ctk.CTkFrame):
    """View 3: Display balanced teams with role info + weight visibility toggle."""

    def __init__(self, master, on_reroll, on_back):
        super().__init__(master, fg_color="transparent")
        self.on_reroll = on_reroll
        self.on_back = on_back
        self.team_a: list[dict] = []
        self.team_b: list[dict] = []
        self.show_weights = ctk.BooleanVar(value=False)
        self.current_mode = "weighted"

        self._build_ui()

    def _build_ui(self):
        # --- Top bar ---
        top_bar = ctk.CTkFrame(self, fg_color=COLORS["bg_surface"], corner_radius=12)
        top_bar.pack(fill="x", padx=10, pady=(10, 4))

        self.mode_label = ctk.CTkLabel(
            top_bar,
            text="",
            font=ctk.CTkFont(size=13),
            text_color=COLORS["accent_gold"],
        )
        self.mode_label.pack(side="left", padx=16, pady=8)

        # Weight toggle switch
        toggle_frame = ctk.CTkFrame(top_bar, fg_color="transparent")
        toggle_frame.pack(side="right", padx=12, pady=6)

        ctk.CTkLabel(
            toggle_frame,
            text="显示权重",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["text_secondary"],
        ).pack(side="left", padx=(0, 6))

        self.weight_switch = ctk.CTkSwitch(
            toggle_frame,
            text="",
            variable=self.show_weights,
            command=self._refresh_display,
            width=36,
            height=20,
            switch_width=34,
            switch_height=16,
            fg_color=COLORS["text_dim"],
            progress_color=COLORS["accent_gold"],
            button_color=COLORS["text_primary"],
            button_hover_color=COLORS["accent_cyan"],
        )
        self.weight_switch.pack(side="left")

        # --- Teams container ---
        teams_frame = ctk.CTkFrame(self, fg_color="transparent")
        teams_frame.pack(fill="both", expand=True, padx=10, pady=(4, 10))

        teams_frame.grid_columnconfigure(0, weight=1)
        teams_frame.grid_columnconfigure(1, weight=0)
        teams_frame.grid_columnconfigure(2, weight=1)
        teams_frame.grid_rowconfigure(0, weight=1)

        # Team A
        self.team_a_frame = ctk.CTkScrollableFrame(
            teams_frame,
            fg_color=COLORS["bg_surface"],
            corner_radius=12,
            border_color=COLORS["accent_cyan"],
            border_width=2,
            width=300,
        )
        self.team_a_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 4))

        # VS
        vs_container = ctk.CTkFrame(teams_frame, fg_color="transparent", width=80)
        vs_container.grid(row=0, column=1, sticky="ns", padx=8)
        vs_container.grid_propagate(False)

        ctk.CTkLabel(
            vs_container,
            text="⚔️\nV S",
            font=ctk.CTkFont(size=38, weight="bold"),
            text_color=COLORS["accent_gold"],
            justify="center",
        ).place(relx=0.5, rely=0.5, anchor="center")

        # Team B
        self.team_b_frame = ctk.CTkScrollableFrame(
            teams_frame,
            fg_color=COLORS["bg_surface"],
            corner_radius=12,
            border_color=COLORS["accent_red"],
            border_width=2,
            width=300,
        )
        self.team_b_frame.grid(row=0, column=2, sticky="nsew", padx=(4, 0))

        # --- Action buttons ---
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=10, pady=(0, 16))

        ctk.CTkButton(
            actions,
            text="🔄 重新分队",
            width=140,
            height=42,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=COLORS["accent_gold"],
            text_color="#000000",
            hover_color=COLORS["accent_cyan"],
            command=lambda: self.on_reroll() if self.on_reroll else None,
        ).pack(side="left", padx=(0, 12))

        ctk.CTkButton(
            actions,
            text="↩ 返回分队",
            width=140,
            height=42,
            font=ctk.CTkFont(size=15),
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["text_secondary"],
            hover_color=COLORS["border"],
            command=lambda: self.on_back() if self.on_back else None,
        ).pack(side="left")

    def display_result(self, team_a: list[dict], team_b: list[dict], mode: str):
        self.team_a = team_a
        self.team_b = team_b
        self.current_mode = mode

        # Compute weight sums (always, for both modes)
        sum_a_t = sum(p["t"] for p in team_a)
        sum_a_d = sum(p["d"] for p in team_a)
        sum_a_s = sum(p["s"] for p in team_a)
        sum_b_t = sum(p["t"] for p in team_b)
        sum_b_d = sum(p["d"] for p in team_b)
        sum_b_s = sum(p["s"] for p in team_b)
        sum_a_all = sum_a_t + sum_a_d + sum_a_s
        sum_b_all = sum_b_t + sum_b_d + sum_b_s
        diff = abs(sum_a_all - sum_b_all)

        mode_icon = "⚖️ 权重模式" if mode == "weighted" else "🎲 随机模式"
        self.mode_label.configure(
            text=f"{mode_icon}  |  "
                 f"🔵 A队 {sum_a_all} (🛡️{sum_a_t} ⚔️{sum_a_d} 💉{sum_a_s})  |  "
                 f"🔴 B队 {sum_b_all} (🛡️{sum_b_t} ⚔️{sum_b_d} 💉{sum_b_s})  |  "
                 f"差距 {diff}"
        )

        self._refresh_display()

    def _refresh_display(self):
        show_w = self.show_weights.get()
        self._render_team(
            self.team_a_frame, self.team_a, "A", COLORS["accent_cyan"], show_w
        )
        self._render_team(
            self.team_b_frame, self.team_b, "B", COLORS["accent_red"], show_w
        )

    def _render_team(self, container, players: list[dict], team_label: str,
                     accent_color: str, show_weights: bool):
        for widget in container.winfo_children():
            widget.destroy()

        if not players:
            ctk.CTkLabel(
                container,
                text="—",
                font=ctk.CTkFont(size=15),
                text_color=COLORS["text_dim"],
            ).pack(pady=30)
            return

        for i, p in enumerate(players):
            role = p.get("assigned_role")
            role_icon = ROLE_ICONS.get(role, "🎯") if role else "🎯"
            role_label = ROLE_LABELS.get(role, "") if role else ""

            slot = ctk.CTkFrame(
                container,
                fg_color=COLORS["bg_elevated"],
                corner_radius=8,
                height=52,
            )
            slot.pack(fill="x", padx=4, pady=3)
            slot.pack_propagate(False)

            # Slot number badge
            badge = ctk.CTkFrame(slot, fg_color=accent_color, corner_radius=6, width=30, height=30)
            badge.pack(side="left", padx=(8, 0), pady=11)
            badge.pack_propagate(False)
            ctk.CTkLabel(
                badge,
                text=str(i + 1),
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color="#000000",
            ).pack()

            # Role icon
            ctk.CTkLabel(
                slot,
                text=role_icon,
                font=ctk.CTkFont(size=18),
            ).pack(side="left", padx=(6, 2), pady=11)

            # Player name
            name_frame = ctk.CTkFrame(slot, fg_color="transparent")
            name_frame.pack(side="left", padx=(2, 0), pady=8)

            ctk.CTkLabel(
                name_frame,
                text=p["name"],
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color=COLORS["text_primary"],
            ).pack(anchor="w")

            if role_label:
                ctk.CTkLabel(
                    name_frame,
                    text=role_label,
                    font=ctk.CTkFont(size=10),
                    text_color=COLORS["text_secondary"],
                ).pack(anchor="w")

            # Weight info (only if toggle is ON)
            if show_weights:
                weight_info = ctk.CTkFrame(slot, fg_color="transparent")
                weight_info.pack(side="right", padx=(0, 8), pady=8)

                w_lines = []
                if role == "T":
                    w_lines.append(f"🛡️{p['t']}")
                elif role == "DPS":
                    w_lines.append(f"⚔️{p['d']}")
                elif role == "S":
                    w_lines.append(f"💉{p['s']}")
                else:
                    w_lines.append(f"🛡️{p['t']} ⚔️{p['d']} 💉{p['s']}")

                ctk.CTkLabel(
                    weight_info,
                    text="\n".join(w_lines),
                    font=ctk.CTkFont(size=10),
                    text_color=COLORS["text_dim"],
                    justify="right",
                ).pack()

            # Spacer
            ctk.CTkFrame(slot, fg_color="transparent").pack(side="left", fill="x", expand=True)

# ============================================================
#  Main Application
# ============================================================

class App(ctk.CTk):
    """Main application window with tab-based navigation."""

    def __init__(self):
        super().__init__()

        self.title(APP_NAME)
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self.minsize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)

        self.update_idletasks()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        x = (screen_w - WINDOW_WIDTH) // 2
        y = (screen_h - WINDOW_HEIGHT) // 2
        self.geometry(f"+{x}+{y}")

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self.current_view = "manage"
        self.last_mode = "weighted"

        self._build_title_bar()
        self._build_tab_bar()
        self._build_views()

        self._switch_view("manage")
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_title_bar(self):
        bar = ctk.CTkFrame(self, fg_color=COLORS["bg_surface"], corner_radius=0, height=50)
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_propagate(False)

        ctk.CTkLabel(
            bar,
            text="⚔️  随机分队器（位置感知版）",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=COLORS["accent_gold"],
        ).pack(side="left", padx=16, pady=10)

        ctk.CTkLabel(
            bar,
            text=f"v{APP_VERSION}",
            font=ctk.CTkFont(size=11),
            text_color=COLORS["text_dim"],
        ).pack(side="right", padx=16, pady=10)

    def _build_tab_bar(self):
        tab_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_dark"], corner_radius=0, height=44)
        tab_frame.grid(row=1, column=0, sticky="ew")
        tab_frame.grid_propagate(False)

        self.tab_buttons: dict[str, ctk.CTkButton] = {}

        tabs = [
            ("manage", "👥 玩家管理"),
            ("build", "🎯 开始分队"),
            ("result", "🏆 结果展示"),
        ]

        for i, (key, label) in enumerate(tabs):
            btn = ctk.CTkButton(
                tab_frame,
                text=label,
                font=ctk.CTkFont(size=14, weight="bold"),
                fg_color=COLORS["bg_surface"],
                text_color=COLORS["text_secondary"],
                hover_color=COLORS["bg_elevated"],
                corner_radius=8,
                height=34,
                command=lambda k=key: self._switch_view(k),
            )
            btn.pack(side="left", padx=(12 if i == 0 else 4, 4), pady=5)
            self.tab_buttons[key] = btn

        self._set_result_tab_enabled(False)

    def _build_views(self):
        self.view_container = ctk.CTkFrame(self, fg_color=COLORS["bg_dark"])
        self.view_container.grid(row=2, column=0, sticky="nsew")
        self.view_container.grid_columnconfigure(0, weight=1)
        self.view_container.grid_rowconfigure(0, weight=1)

        self.manage_view = PlayerManageView(
            self.view_container,
            on_players_changed=self._on_players_changed,
        )
        self.build_view = TeamBuildView(
            self.view_container,
            on_balance=self._on_balance,
        )
        self.result_view = ResultView(
            self.view_container,
            on_reroll=self._on_reroll,
            on_back=self._on_back,
        )

    def _switch_view(self, view_name: str):
        for widget in self.view_container.winfo_children():
            widget.pack_forget()
            widget.grid_forget()
            widget.place_forget()

        if view_name == "manage":
            self.manage_view.pack(fill="both", expand=True)
            self.manage_view.refresh()
        elif view_name == "build":
            self.build_view.pack(fill="both", expand=True)
            self.build_view.refresh()
        elif view_name == "result":
            if not self.result_view.team_a:
                return
            self.result_view.pack(fill="both", expand=True)

        for key, btn in self.tab_buttons.items():
            if key == view_name:
                btn.configure(fg_color=COLORS["accent_gold"], text_color="#000000")
            else:
                btn.configure(fg_color=COLORS["bg_surface"], text_color=COLORS["text_secondary"])

        self.current_view = view_name

    def _set_result_tab_enabled(self, enabled: bool):
        btn = self.tab_buttons.get("result")
        if btn:
            if enabled:
                btn.configure(state="normal", text_color=COLORS["text_secondary"])
            else:
                btn.configure(state="disabled", text_color=COLORS["text_dim"])

    def _on_players_changed(self):
        pass

    def _on_balance(self, team_a: list[dict], team_b: list[dict], mode: str):
        self.last_mode = mode
        self.result_view.display_result(team_a, team_b, mode)
        self._set_result_tab_enabled(True)
        self._switch_view("result")

    def _on_reroll(self):
        players = DataManager.load()
        selected_ids = [
            pid for pid, var in self.build_view.player_check_vars.items() if var.get()
        ]
        selected = [{**p} for p in players if p["id"] in selected_ids]

        # Apply lock overrides
        rev = {"不锁": None, "🛡️ T": "T", "⚔️ DPS": "DPS", "💉 S": "S"}
        for p in selected:
            if p["id"] in self.build_view.player_lock_vars:
                p["locked_role"] = rev.get(
                    self.build_view.player_lock_vars[p["id"]].get()
                )

        team_size = self.build_view.team_size.get()
        mode = self.build_view.mode.get()

        if mode == "random":
            team_a, team_b = balance_random(selected, team_size)
        else:
            team_a, team_b, error = balance_weighted_with_roles(selected, team_size)
            if error:
                Toast(self, error, "error")
                return

        self.result_view.display_result(team_a, team_b, mode)

    def _on_back(self):
        self._switch_view("build")

    def _on_close(self):
        self.destroy()

# ============================================================
#  Entry Point
# ============================================================

def main():
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
