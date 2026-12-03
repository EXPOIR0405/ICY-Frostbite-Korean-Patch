"""ICY: Frostbite Edition 비공식 한국어 패치 (팬 번역)

- 원본 게임 파일은 포함하지 않습니다. 설치된 게임 파일을 읽어서 한국어를 넣습니다.
- 한국어는 게임 옵션의 '러시아어' 자리에 들어갑니다 (영어는 그대로).
- 설치 전에 원본을 IcyFrostbite_Data\\ko_patch_backup 에 백업하고, '제거'로 되돌릴 수 있습니다.
"""
import copy, hashlib, json, os, re, shutil, subprocess, sys, traceback
from xml.sax.saxutils import escape

DATA_FILES = ("resources.assets", "sharedassets3.assets")
EXE = "IcyFrostbite.exe"
UNITY_VER = "2017.4.1f1"
DB_PATH_ID = 105
SLOT = "RU"
BACKUP_DIR = "ko_patch_backup"


def res_path(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def sha256(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def tm_key(s):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:20]


def steam_libraries():
    libs = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            libs.append(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        pass
    libs.append(r"C:\Program Files (x86)\Steam")
    for root in list(libs):
        vdf = os.path.join(root, "steamapps", "libraryfolders.vdf")
        if os.path.exists(vdf):
            txt = open(vdf, encoding="utf-8", errors="ignore").read()
            libs += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', txt)]
    return libs


def find_game():
    if len(sys.argv) > 1 and os.path.exists(os.path.join(sys.argv[1], EXE)):
        return sys.argv[1]
    here = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    cands = [here] + [os.path.join(l, "steamapps", "common", "ICY Frostbite Edition") for l in steam_libraries()]
    for c in cands:
        if os.path.exists(os.path.join(c, EXE)):
            return c
    print("게임 폴더를 찾지 못했습니다.")
    p = input("IcyFrostbite.exe 가 있는 폴더 경로를 붙여넣어 주세요: ").strip().strip('"')
    if os.path.exists(os.path.join(p, EXE)):
        return p
    raise SystemExit("그 폴더에 IcyFrostbite.exe 가 없습니다.")


def game_running():
    try:
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {EXE}"], capture_output=True, text=True).stdout
        return EXE.lower() in out.lower()
    except Exception:
        return False


def prepare_backup(data_dir, orig):
    bdir = os.path.join(data_dir, BACKUP_DIR)
    os.makedirs(bdir, exist_ok=True)
    for n in DATA_FILES:
        b = os.path.join(bdir, n)
        if os.path.exists(b) and sha256(b) == orig[n]:
            continue
        cur = os.path.join(data_dir, n)
        if sha256(cur) != orig[n]:
            raise SystemExit(
                f"{n} 파일이 패치가 만들어진 원본과 다릅니다.\n"
                "스팀에서 [속성 → 설치된 파일 → 게임 파일 무결성 검사]를 한 뒤 다시 실행해 주세요.\n"
                "(그래도 같은 메시지가 나오면 게임이 업데이트되어 이 패치와 버전이 맞지 않는 것입니다.)")
        shutil.copy2(cur, b)
    return bdir


def load_env(path, game_dir):
    import UnityPy
    from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator
    env = UnityPy.load(path)
    gen = TypeTreeGenerator(UNITY_VER)
    gen.load_local_game(game_dir)
    env.typetree_generator = gen
    return env


def text(ta):
    return ta.m_Script if isinstance(ta.m_Script, str) else ta.m_Script.decode("utf-8")


def retarget(node, old, new):
    if isinstance(node, dict):
        for k, v in node.items():
            if k.lower().endswith("conversationid") and v == old:
                node[k] = new
            else:
                retarget(v, old, new)
    elif isinstance(node, list):
        for v in node:
            retarget(v, old, new)


def fix_original_bugs(title, entries):
    """원본 게임(영어판도 동일)의 막다른 대화 수정. 한국어 슬롯에만 적용.
    - 보리스 «이제 어쩌지?»: 터널 임무를 이미 받은 뒤엔 이어질 대사가 없어 대화가 그냥 닫힘
    - 정원 입구: 씨앗을 버넌에게 넘긴 뒤(VeganHeist 3) 맞는 장면이 없어 화면이 바로 닫힘
    """
    E = {e["id"]: e for e in entries}
    if title == "Insediamenti/Eden/Boris":
        links = copy.deepcopy(E[8]["outgoingLinks"])
        for l in links:
            l["originDialogueID"] = 117
        E[117]["outgoingLinks"] = links
        E[95]["conditionsString"] = 'Variable["PlotVariables.Ending"] >= 2'
    elif title == "Insediamenti/The Garden/Garden Main":
        E[135]["conditionsString"] = 'Variable["Quests.VeganHeist"] >= 2'


def install(game_dir, data_dir, patch):
    bdir = prepare_backup(data_dir, patch["orig"])
    # always start from the pristine originals (other asset files in data_dir are needed as dependencies)
    for n in DATA_FILES:
        shutil.copy2(os.path.join(bdir, n), os.path.join(data_dir, n))
    print("1/2 메뉴·아이템 글자 넣는 중...")
    res = load_env(os.path.join(data_dir, "resources.assets"), game_dir)
    tas = {o.read().m_Name: o.read() for o in res.objects if o.type.name == "TextAsset"}
    ko_strings = patch["strings"]

    def sub(m):
        return m.group(1) + escape(ko_strings[m.group(2)]) + m.group(4) if m.group(2) in ko_strings else m.group(0)

    slot_ta = tas["strings" + SLOT.capitalize()]
    slot_ta.m_Script = re.sub(r"(<id>(.*?)</id>\s*<value>)(.*?)(</value>)", sub, text(tas["stringsEn"]), flags=re.S)
    slot_ta.save()
    new_res = res.file.save()

    print("2/2 대사 넣는 중... (1~2분 걸릴 수 있어요)")
    env = load_env(os.path.join(data_dir, "sharedassets3.assets"), game_dir)
    obj = next(o for o in env.objects if o.path_id == DB_PATH_ID and o.type.name == "MonoBehaviour")
    tree = obj.read_typetree()
    convs = {next(f["value"] for f in c["fields"] if f["title"] == "Title"): c for c in tree["conversations"]}
    tm, by_id = patch["tm"], patch["dialogue"]
    done = left = 0
    for title, en in convs.items():
        if not title.startswith("EN/"):
            continue
        slot = convs.get(SLOT + title[2:])
        if slot is None:
            continue
        entries = copy.deepcopy(en["dialogueEntries"])
        retarget(entries, en["id"], slot["id"])
        tr = by_id.get(str(en["id"]), {})
        for e in entries:
            for f in e["fields"]:
                if f["title"] not in ("Dialogue Text", "Menu Text"):
                    continue
                ko = tr.get(f"{e['id']}|{f['title']}") or tm.get(tm_key(f["value"]))
                if ko:
                    f["value"] = ko
                    done += 1
                elif f["value"].strip():
                    left += 1
        fix_original_bugs(title[3:], entries)
        slot["dialogueEntries"] = entries
    obj.save_typetree(tree)
    new_shared = env.file.save()

    del res, env, obj, tas, slot_ta
    import gc
    gc.collect()
    for n, data in (("resources.assets", new_res), ("sharedassets3.assets", new_shared)):
        tmp = os.path.join(data_dir, n + ".kotmp")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, os.path.join(data_dir, n))
    print(f"\n완료! 대사 {done:,}줄 한국어 (미번역 {left}줄)")
    print("게임 실행 → 옵션 → 언어에서 '한국어'(원래 러시아어 자리)를 고르세요.")


def uninstall(data_dir, patch):
    bdir = os.path.join(data_dir, BACKUP_DIR)
    if not os.path.isdir(bdir):
        print("백업이 없습니다. 스팀에서 '게임 파일 무결성 검사'를 하면 원래대로 돌아갑니다.")
        return
    for n in DATA_FILES:
        b = os.path.join(bdir, n)
        if os.path.exists(b) and sha256(b) == patch["orig"][n]:
            shutil.copy2(b, os.path.join(data_dir, n))
    shutil.rmtree(bdir)
    print("원래 상태로 되돌렸습니다.")


def main():
    print("=" * 52)
    print(" ICY: Frostbite Edition 비공식 한국어 패치 (팬 번역)")
    print("=" * 52)
    patch = json.load(open(res_path("ko_patch.json"), encoding="utf-8"))
    game_dir = find_game()
    data_dir = os.path.join(game_dir, "IcyFrostbite_Data")
    print("게임 폴더:", game_dir)
    while game_running() and not os.environ.get("ICYKO_SKIP_RUNCHECK"):
        input("\n게임이 실행 중입니다. 게임을 완전히 끈 뒤 Enter를 눌러 주세요...")
    choice = input("\n1) 한국어 패치 설치   2) 패치 제거(원래대로)\n번호를 입력하고 Enter: ").strip()
    if choice == "1":
        install(game_dir, data_dir, patch)
    elif choice == "2":
        uninstall(data_dir, patch)
    else:
        print("취소했습니다.")


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if e.code not in (None, 0):
            print("\n" + str(e.code))
    except PermissionError:
        print("\n파일을 쓸 권한이 없습니다. 이 프로그램을 마우스 오른쪽 → '관리자 권한으로 실행' 해 주세요.")
    except Exception:
        print("\n오류가 났습니다. 아래 내용을 제작자에게 알려 주세요:\n")
        traceback.print_exc()
    try:
        input("\nEnter를 누르면 창이 닫힙니다...")
    except EOFError:
        pass
