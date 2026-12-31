<div align="center">

# AniLex – Your Personal Anime Tracker

A modern, fast, and native desktop client for AniList.

![C++20](https://img.shields.io/badge/C%2B%2B-20-00599C?logo=cplusplus&logoColor=white)
![Qt](https://img.shields.io/badge/Qt-6-41CD52?logo=qt&logoColor=white)
[![Crowdin](https://badges.crowdin.net/anilex/localized.svg)](https://crowdin.com/project/anilex)
![Status](https://img.shields.io/badge/Status-Under%20Development-orange)
[![License](https://img.shields.io/github/license/x8laye4r/AniLex)](LICENSE)

</div>

> [!WARNING]
> **Unofficial App:** AniLex is not affiliated with AniList or any of its affiliates. 

> [!NOTE]
> **Active Development & OS Support:** 
> * **Linux:** Actively tested and primarily developed for it 
> * **Windows:** Planned and will be tested later 
> * **macOS:** Not planned due to lack of system to test it on
>
> *__Disclaimer:__* This is my first major C++ project and desktop application. Things might break, crash, or summon undefined behavior while developing it until everything works as intended.

---

## About 

_**AniLex**_ is a native desktop app to manage your Anime, Manga, and Light Novel lists using the AniList GraphQL API.  
It's designed specifically for Windows/Linux users who want a clean, modern interface – no outdated UI, no web wrappers, no bloat.

### Why AniLex?

I noticed that most AniList-based trackers either:
- Look outdated, especially on Windows (don't get me wrong they have cool features)
- Are web-only add-ons for Firefox or Chrome
- Lack a clean, intuitive UI

AniLex aims to fix that by being:
- A native Windows/Linux app (no Electron, no browser)
- Clean and modern UI look
- Highly customizable
- Built for users who like to tweak their setup, but also who want something out of the box
- Planned will be a Plugin System, but I don't know if I get that to work in C++

---

### Used in this Project
- **Language:** [C++20](https://en.cppreference.com/cpp/20)
- **Framework:** [Qt6](https://www.qt.io/development/qt-framework/qt6)
- **Libraries:** [QtKeychain](https://github.com/frankosterfeld/qtkeychain)
- **Python**: [CodeGen](https://www.python.org/)
- **API:** [AniList GraphQL](https://docs.anilist.co/)

---

### Compilation 

#### Needed dependencies 
1. [uv package manager](https://github.com/astral-sh/uv#installation)
2. [c++ compiler](https://gcc.gnu.org/)
3. [qt6](https://www.qt.io/)
4. [cmake](https://cmake.org/)

Compilation steps: 
```bash
# Generate needed GraphQL code 
cd codegen 
uv venv 
source .venv/bin/activate
uv pip install -r requirements.txt 
uv run main.py 

cd .. 
# If you have Ninja installed use -G Ninja 
# Depending of if you want to build Debug or Release set 
# it to -DCMAKE_BUILD_TYPE=Debug or -DCMAKE_BUILD_TYPE=Release
cmake -S . -B build -DCMAKE_BUILD_TYPE=Debug
cmake --build build
```

Run it: 
```bash 
chmod +x ./build/src/AniLex
./build/src/AniLex &
```

---

### Naming

As a German programming student, I took inspiration from the word **"Lexikon"** (meaning encyclopedia or dictionary).  
Combining that with **"Ani"** for anime, I came up with **AniLex** – a name that reflects both structure and focus: an organized place for all your anime data

---

### Contributing

AniLex is a personal learning project, but I'm always happy if someone wants to contribute!

If you're interested in helping out – whether it's writing better code, improving the UI, suggesting features, or just fixing typos – feel free to open issues or send pull requests.

I'm still learning, so please be patient if I ask questions or need a bit of help understanding your code

Any contribution, no matter how small, is welcome!

Contact me via:
- **Discord:** `x8laye4r`
- **E-Mail:** [contact@mail.x8laye4r.net](mailto:contact@mail.x8laye4r.net)
