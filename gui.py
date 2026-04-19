#!/usr/bin/env python3
"""
YouTube自動アップロード GUIアプリ
"""

import threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk
from pathlib import Path

from upload import (
    SCRIPT_DIR, CLIENT_SECRETS_FILE,
    load_config, get_authenticated_service,
    get_video_files, upload_video, move_completed_file,
)
from googleapiclient.errors import HttpError


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("YouTube アップローダー")
        self.resizable(False, False)

        # アンチエイリアス設定（ウィジェット生成前に適用）
        self.option_add("*Xft.antialias", 1)
        self.option_add("*Xft.hinting", 1)
        self.option_add("*Xft.hintstyle", "hintfull")
        self.option_add("*Xft.rgba", "rgb")

        # デフォルトフォントをNoto Sans CJK JPに設定
        font = ("Noto Sans CJK JP", 12)
        for name in ("TkDefaultFont", "TkTextFont", "TkFixedFont", "TkMenuFont", "TkHeadingFont"):
            tkfont.nametofont(name).configure(family="Noto Sans CJK JP", size=12)
        self.option_add("*Font", font)

        self.config_data = load_config()
        self._build_ui()

    def _build_ui(self):
        pad = {"padx": 16, "pady": 8}

        # フォルダ選択
        folder_frame = tk.Frame(self)
        folder_frame.pack(fill="x", **pad)

        self.folder_var = tk.StringVar(value=self.config_data.get("upload_folder", ""))
        tk.Label(folder_frame, text="動画フォルダ:", anchor="w").pack(side="left")
        tk.Entry(folder_frame, textvariable=self.folder_var, width=40).pack(side="left", padx=(8, 4))
        tk.Button(folder_frame, text="選択", command=self._choose_folder).pack(side="left")

        # 公開設定
        privacy_frame = tk.Frame(self)
        privacy_frame.pack(fill="x", **pad)

        tk.Label(privacy_frame, text="公開設定:      ", anchor="w").pack(side="left")
        self.privacy_var = tk.StringVar(value=self.config_data.get("default_privacy", "private"))
        for value, label in [("private", "非公開"), ("unlisted", "限定公開"), ("public", "公開")]:
            tk.Radiobutton(privacy_frame, text=label, variable=self.privacy_var, value=value).pack(side="left")

        # ファイル一覧
        list_frame = tk.LabelFrame(self, text="アップロード対象")
        list_frame.pack(fill="both", expand=True, padx=16, pady=4)

        self.file_listbox = tk.Listbox(list_frame, height=8, width=60)
        self.file_listbox.pack(fill="both", expand=True, padx=8, pady=8)

        tk.Button(self, text="一覧を更新", command=self._refresh_files).pack(pady=4)

        # 進捗バー
        self.progress_var = tk.DoubleVar()
        self.progress = ttk.Progressbar(self, variable=self.progress_var, maximum=100, length=400)
        self.progress.pack(padx=16, pady=4)

        # ステータス
        self.status_var = tk.StringVar(value="待機中")
        tk.Label(self, textvariable=self.status_var, anchor="w").pack(fill="x", padx=16)

        # アップロードボタン
        self.upload_btn = tk.Button(
            self, text="アップロード開始", font=("Noto Sans CJK JP", 12),
            bg="#ff0000", fg="white", activebackground="#cc0000", activeforeground="white",
            height=2, command=self._start_upload,
        )
        self.upload_btn.pack(fill="x", padx=16, pady=12)

        self._refresh_files()

    def _choose_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.folder_var.set(folder)
            self._refresh_files()

    def _refresh_files(self):
        self.file_listbox.delete(0, tk.END)
        folder = self.folder_var.get()
        if not folder:
            return
        files = get_video_files(folder, self.config_data["video_extensions"])
        for f in files:
            self.file_listbox.insert(tk.END, f.name)
        self.status_var.set(f"{len(files)} 件のファイルが見つかりました" if files else "動画ファイルが見つかりません")

    def _start_upload(self):
        folder = self.folder_var.get()
        if not folder:
            messagebox.showwarning("未選択", "動画フォルダを選択してください")
            return

        files = get_video_files(folder, self.config_data["video_extensions"])
        if not files:
            messagebox.showwarning("ファイルなし", "アップロードする動画ファイルが見つかりません")
            return

        if not CLIENT_SECRETS_FILE.exists():
            messagebox.showerror("エラー", f"client_secrets.json が見つかりません\n{CLIENT_SECRETS_FILE}")
            return

        self.upload_btn.config(state="disabled")
        self.progress_var.set(0)
        threading.Thread(target=self._upload_worker, args=(files,), daemon=True).start()

    def _upload_worker(self, files):
        try:
            self._set_status("YouTubeに接続中...")
            youtube = get_authenticated_service()
        except Exception as e:
            self._set_status(f"認証エラー: {e}")
            self._enable_button()
            return

        total = len(files)
        success = 0
        errors = 0

        for i, file_path in enumerate(files):
            self._set_status(f"アップロード中 ({i + 1}/{total}): {file_path.name}")
            try:
                self._upload_with_progress(youtube, file_path, i, total)
                move_completed_file(file_path, self.config_data["completed_folder"])
                success += 1
            except HttpError as e:
                errors += 1
                self._set_status(f"エラー: {file_path.name} - {e}")
            except Exception as e:
                errors += 1
                self._set_status(f"エラー: {file_path.name} - {e}")

        self.progress_var.set(100)
        self._set_status(f"完了！ 成功: {success}件 / 失敗: {errors}件")
        self.after(0, self._refresh_files)
        self._enable_button()

        if errors == 0:
            self.after(0, lambda: messagebox.showinfo("完了", f"{success}件アップロードしました！"))
        else:
            self.after(0, lambda: messagebox.showwarning("完了（一部エラー）", f"成功: {success}件\n失敗: {errors}件"))

    def _upload_with_progress(self, youtube, file_path: Path, file_index: int, total: int):
        from googleapiclient.http import MediaFileUpload

        body = {
            "snippet": {
                "title": file_path.stem,
                "description": "",
                "tags": [],
                "categoryId": "22",
            },
            "status": {
                "privacyStatus": self.privacy_var.get(),
                "selfDeclaredMadeForKids": False,
            },
        }
        media = MediaFileUpload(str(file_path), chunksize=1024 * 1024, resumable=True)
        request = youtube.videos().insert(part=",".join(body.keys()), body=body, media_body=media)

        response = None
        while response is None:
            status, response = request.next_chunk()
            if status:
                file_progress = status.progress()
                overall = ((file_index + file_progress) / total) * 100
                self.progress_var.set(overall)

    def _set_status(self, text: str):
        self.after(0, lambda: self.status_var.set(text))

    def _enable_button(self):
        self.after(0, lambda: self.upload_btn.config(state="normal"))


if __name__ == "__main__":
    app = App()
    app.mainloop()
