#! python3
"""ベール製造計画 セットアップ（ダブルクリックで実行）。初回もバージョンアップも同じ手順。

スマート アプリ コントロールが有効な PC では、メールやダウンロードで受け取った .bat が
「インターネットから来た危険な拡張子」としてブロックされるため、セットアップは Python で行う。

  1. Python のバージョンと tkinter を確認
  2. 入力済みのデータを確認（あれば引き継ぎ、念のため複製を作る。データは変更しない）
  3. このフォルダに仮想環境（.venv）を作成
  4. wheels フォルダから追加パッケージを導入（インターネット不要）
  5. 動作確認
  6. デスクトップにショートカットを作成
"""
import base64
import datetime
import os
import shutil
import subprocess
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(HERE, ".venv")
PY = os.path.join(VENV, "Scripts", "python.exe")
PYW = os.path.join(VENV, "Scripts", "pythonw.exe")
ICON = os.path.join(HERE, "bale_planner", "assets", "app.ico")
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "BalePlanner")
DB = os.path.join(DATA_DIR, "bale_planner.db")
STEPS = 6
SHORTCUTS = [("ベール製造計画", ""), ("ベール製造計画（全画面）", "--fullscreen")]


def step(n, text):
    print(f"[{n}/{STEPS}] {text}", flush=True)


def run(args):
    r = subprocess.run(args, cwd=HERE, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"コマンドが失敗しました: {' '.join(args)}\n{r.stdout}\n{r.stderr}")
    return r.stdout


def app_version() -> str:
    try:
        with open(os.path.join(HERE, "bale_planner", "__init__.py"), encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("__version__"):
                    return line.split("=")[1].strip().strip("\"'")
    except OSError:
        pass
    return "?"


def backup_data() -> None:
    """入力済みのデータがあれば、引き継ぐことを表示し、同じフォルダに複製を作る（元のファイルは変更しない）。"""
    if not os.path.exists(DB):
        print("      入力済みのデータはありません（初めてのセットアップ）")
        return
    stamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    dest = os.path.join(DATA_DIR, f"bale_planner.backup-setup-{stamp}.db")
    shutil.copy2(DB, dest)
    print(f"      入力済みのデータがあります。そのまま引き継ぎます: {DB}")
    print(f"      念のため複製を作りました: {dest}")


def make_shortcut(name: str, args: str) -> str:
    """デスクトップにショートカット（.lnk）を作る。pythonw を直接起動するので .bat を使わない。"""
    q = lambda s: s.replace("'", "''")
    ps = (
        "$s = New-Object -ComObject WScript.Shell;"
        "$d = [Environment]::GetFolderPath('Desktop');"
        f"$p = Join-Path $d '{q(name)}.lnk';"
        "$l = $s.CreateShortcut($p);"
        f"$l.TargetPath = '{q(PYW)}';"
        f"$l.Arguments = '-m bale_planner.app {q(args)}'.Trim();"
        f"$l.WorkingDirectory = '{q(HERE)}';"
        f"$l.IconLocation = '{q(ICON)}';"
        "$l.Save(); Write-Output $p"
    )
    enc = base64.b64encode(ps.encode("utf-16-le")).decode()
    return run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc]).strip()


def main(no_shortcut: bool) -> None:
    step(1, "Python を確認しています...")
    print(f"      Python {sys.version.split()[0]}  ({sys.executable})")
    if sys.version_info < (3, 11):
        raise RuntimeError("Python 3.11 以降が必要です。同梱の python-3.12.10-amd64.exe をインストールしてください。")
    try:
        import tkinter  # noqa: F401
    except ImportError:
        raise RuntimeError("この Python には画面表示の部品（tcl/tk）がありません。\n"
                           "Python のインストーラを再実行 →「Modify」→「tcl/tk and IDLE」にチェックしてください。")

    step(2, "入力済みのデータを確認しています...")
    backup_data()

    step(3, "仮想環境（.venv）を作成しています...")
    if os.path.exists(VENV):
        try:
            shutil.rmtree(VENV)
        except OSError:
            raise RuntimeError("アプリが起動したままのため、古いファイルを置き換えられません。\n"
                               "アプリを終了してから、もう一度 setup_env.py を実行してください。")
    run([sys.executable, "-m", "venv", VENV])

    step(4, "追加パッケージを導入しています（インターネット不要）...")
    run([PY, "-m", "pip", "install", "--no-index", "--find-links", "wheels", "-r", "requirements.txt",
         "-q", "--disable-pip-version-check"])

    step(5, "動作確認をしています...")
    check = os.path.join(HERE, "setup_check.txt")
    r = subprocess.run([PY, "-m", "bale_planner.app", "--check", check], cwd=HERE)
    with open(check, encoding="utf-8") as fh:
        print("      " + fh.read().replace("\n", "\n      "))
    if r.returncode != 0:
        raise RuntimeError("動作確認に失敗しました。setup_check.txt を開発担当に送ってください。")

    step(6, "デスクトップにショートカットを作成しています...")
    if no_shortcut:
        print("      （スキップ）")
    else:
        for name, args in SHORTCUTS:
            try:
                print("      作成: " + make_shortcut(name, args))
            except Exception as e:
                print(f"      作成できませんでした（{name}）: 手順書の「ショートカットを手動で作る」を参照してください")
                print("      " + str(e).splitlines()[0])

    print()
    print("=" * 70)
    print(f" セットアップが完了しました。（バージョン {app_version()}）")
    print(" デスクトップの「ベール製造計画」または「ベール製造計画（全画面）」から起動してください。")
    print("=" * 70)


if __name__ == "__main__":
    ok = True
    try:
        main(no_shortcut="--no-shortcut" in sys.argv)
    except Exception as e:
        ok = False
        print()
        print("!" * 70)
        print(" エラー: " + str(e))
        print("!" * 70)
        if not isinstance(e, RuntimeError):
            traceback.print_exc()
        print(" この画面の写真を撮って、開発担当に送ってください。")
    if "--no-pause" not in sys.argv:
        input("\nEnter キーを押すと閉じます...")
    sys.exit(0 if ok else 1)
