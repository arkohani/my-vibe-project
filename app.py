import streamlit as st
import os
import google.generativeai as genai
from github import Github, Auth
import difflib
import subprocess
from pathlib import Path
from dotenv import load_dotenv
from PIL import Image

# --- 1. PERSISTENCE & KEYS ---
load_dotenv()
DEFAULT_GEMINI_KEY = os.getenv("GEMINI_API_KEY", "")
DEFAULT_GH_TOKEN = os.getenv("GITHUB_TOKEN", "")

st.set_page_config(page_title="Vibe Center", layout="wide", page_icon="🚀")

# --- 2. SESSION STATE ---
if "codebase" not in st.session_state: st.session_state.codebase = {}
if "chat_history" not in st.session_state: st.session_state.chat_history = []
if "proposed_changes" not in st.session_state: st.session_state.proposed_changes = {}

# --- 3. SIDEBAR AUTH & TOOLS ---
with st.sidebar:
    st.title("🛡️ Command Center")
    with st.expander("🔑 API Credentials", expanded=False):
        google_key = st.text_input("Gemini API Key", value=DEFAULT_GEMINI_KEY, type="password")
        gh_token = st.text_input("GitHub Token (Classic)", value=DEFAULT_GH_TOKEN, type="password")
    
    if google_key:
        genai.configure(api_key=google_key)
        model = genai.GenerativeModel('gemini-1.5-pro')
        st.success("Gemini Ready")
    
    st.divider()
    st.header("🖼️ Visual Context")
    uploaded_image = st.file_uploader("Upload Error or UX Sketch", type=['png', 'jpg', 'jpeg'])
    if uploaded_image:
        st.image(uploaded_image, caption="AI will see this", use_container_width=True)

    st.divider()
    st.header("🐚 Sidebar Terminal")
    test_cmd = st.text_input("Command", "ls -la")
    if st.button("Run Command"):
        res = subprocess.run(test_cmd, shell=True, capture_output=True, text=True)
        st.code(res.stdout or res.stderr)

# --- 4. CORE FUNCTIONS ---
def scan_folder(path, include_hidden=True):
    files_found = {}
    path_obj = Path(path)
    # Things we should NEVER scan (thousands of files that break AI memory)
    hard_ignore = {'.venv', 'venv', 'node_modules', '.git', '__pycache__', '.DS_Store'}
    
    valid_exts = ('.py', '.js', '.jsx', '.ts', '.tsx', '.html', '.css', '.json', '.yaml', '.md', '.env', '.gitignore')
    
    for root, dirs, files in os.walk(path):
        # Prevent walking into virtual envs
        dirs[:] = [d for d in dirs if d not in hard_ignore]
        
        for file in files:
            # Skip dot-files if include_hidden is False (except common config)
            if not include_hidden and file.startswith('.') and file not in ['.env', '.gitignore']:
                continue
                
            if file.endswith(valid_exts) or file in ['.env', '.gitignore']:
                full_path = Path(root) / file
                try:
                    rel_path = full_path.relative_to(path_obj)
                    with open(full_path, 'r', encoding='utf-8') as f:
                        files_found[str(rel_path)] = f.read()
                except: pass
    return files_found

def get_code_context():
    ctx = "PROJECT CODEBASE:\n"
    for path, content in st.session_state.codebase.items():
        ctx += f"\n--- FILE: {path} ---\n{content}\n"
    return ctx

# --- 5. MAIN UI TABS ---
# This defines the variables that caused your NameError!
tab_load, tab_chat, tab_review, tab_github = st.tabs([
    "📂 1. Load Project", 
    "💬 2. Vibe Chat", 
    "🔍 3. Review Changes", 
    "🚢 4. GitHub Actions"
])

# --- TAB 1: LOAD PROJECT ---
with tab_load:
    col1, col2 = st.columns([1, 1])
    with col1:
        st.subheader("Local Configuration")
        # Default to current directory
        path_input = st.text_input("Project Folder Path:", value=os.getcwd())
        show_dot_files = st.checkbox("Include hidden files (.env, .gitignore)", value=True)
        
        if st.button("🚀 Map My Project"):
            st.session_state.codebase = scan_folder(path_input, include_hidden=show_dot_files)
            st.success(f"Successfully mapped {len(st.session_state.codebase)} files!")
            st.balloons()
    
    with col2:
        st.subheader("AI Context Map")
        if st.session_state.codebase:
            for f in sorted(st.session_state.codebase.keys()):
                icon = "🔐" if ".env" in f else "📄"
                st.text(f"{icon} {f}")
        else:
            st.info("Scan a folder to let the AI see your code.")

# --- TAB 2: VIBE CHAT ---
with tab_chat:
    st.subheader("Multimodal Vibe Coding")
    
    # Display History
    for msg in st.session_state.chat_history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    if prompt := st.chat_input("What are we building? (Describe or reference the code)"):
        st.session_state.chat_history.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        # Build Multimodal Prompt
        full_content = [f"CONTEXT:\n{get_code_context()}\n\nUSER REQUEST: {prompt}\n\nIMPORTANT: If you suggest code changes, use the format:\nFILEPATH: path/to/file\nCODE:\n(full content)\n---NEXT---"]
        
        if uploaded_image:
            img = Image.open(uploaded_image)
            full_content.append(img)
            full_content.append("The user has attached an image (Error or Sketch) above. Reference it in your solution.")

        with st.chat_message("assistant"):
            with st.spinner("Analyzing codebase and vibes..."):
                response = model.generate_content(full_content)
                st.markdown(response.text)
                st.session_state.chat_history.append({"role": "assistant", "content": response.text})
                
                # Auto-parse code blocks
                if "FILEPATH:" in response.text:
                    parts = response.text.split("---NEXT---")
                    for p in parts:
                        if "FILEPATH:" in p:
                            fpath = p.split("FILEPATH:")[1].split("CODE:")[0].strip()
                            fcode = p.split("CODE:")[1].strip()
                            st.session_state.proposed_changes[fpath] = fcode
                    st.info("✨ Code changes detected! Move to 'Review Changes' tab.")

# --- TAB 3: REVIEW CHANGES ---
with tab_review:
    if not st.session_state.proposed_changes:
        st.info("No proposed changes yet. Describe a feature in the Vibe Chat first.")
    else:
        for path, new_code in st.session_state.proposed_changes.items():
            with st.expander(f"Review: {path}", expanded=True):
                old = st.session_state.codebase.get(path, "")
                diff = list(difflib.unified_diff(old.splitlines(), new_code.splitlines(), lineterm=''))
                
                if not diff:
                    st.write("AI suggested code matches existing file.")
                else:
                    st.code("\n".join(diff), language='diff')
                
                c1, c2 = st.columns(2)
                if c1.button(f"✅ Accept & Write {path}"):
                    # Update Memory
                    st.session_state.codebase[path] = new_code
                    # Update Disk
                    full_disk_path = Path(path_input) / path
                    full_disk_path.parent.mkdir(parents=True, exist_ok=True)
                    with open(full_disk_path, 'w', encoding='utf-8') as f:
                        f.write(new_code)
                    st.toast(f"Saved {path} to disk!")
                
                if c2.button(f"❌ Discard {path}"):
                    del st.session_state.proposed_changes[path]
                    st.rerun()

# --- TAB 4: GITHUB ACTIONS ---
with tab_github:
    st.subheader("Sync to GitHub")
    repo_name = st.text_input("Target Repo Name:", value="my-vibe-project")
    
    col_a, col_b = st.columns(2)
    
    with col_a:
        st.write("### Easy Push")
        if st.button("🚀 Push All Files to GitHub"):
            try:
                auth = Auth.Token(gh_token)
                g = Github(auth=auth)
                user = g.get_user()
                
                try:
                    repo = user.get_repo(repo_name)
                    st.info(f"Syncing to existing repo: {repo_name}")
                except:
                    repo = user.create_repo(repo_name)
                    st.success(f"Created new repo: {repo_name}")

                for path, content in st.session_state.codebase.items():
                    if path == ".env": continue # SAFETY: Never push .env
                    try:
                        f = repo.get_contents(path)
                        repo.update_file(path, "Vibe Update", content, f.sha)
                    except:
                        repo.create_file(path, "Vibe Init", content)
                st.success(f"All files (excluding .env) pushed to {repo.html_url}")
            except Exception as e:
                st.error(f"GitHub Error: {e}")

    with col_b:
        st.write("### Safety Checks")
        if st.button("🛡️ Create .gitignore"):
            ignore_content = ".env\n.venv/\nvenv/\n__pycache__/\n.DS_Store"
            with open(Path(path_input) / ".gitignore", 'w') as f:
                f.write(ignore_content)
            st.success("Created .gitignore (Hidden .env will now be safe)")

        if st.button("📦 Freeze Requirements"):
            res = subprocess.run("pip freeze", shell=True, capture_output=True, text=True)
            with open(Path(path_input) / "requirements.txt", 'w') as f:
                f.write(res.stdout)
            st.success("requirements.txt generated!")