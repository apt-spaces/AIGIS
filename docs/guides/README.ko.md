# AIGIS 빠른 가이드 (v1.5.0)

AIGIS는 **APT.Spaces**가 만든 **QGIS 3.40–3.44+**(Qt5 및 Qt6 지원)용 오픈소스 AI 플러그인입니다. `@mention` 자동 완성으로 레이어를 확인하고, Processing 도구 실행, 배경지도 추가, OpenStreetMap 데이터 다운로드, GeoPackage 및 PostGIS SQL 조회, Print Layout Designer 작업, 다중 사용자 `memory.md` 프로필에 작업 환경 저장까지 QGIS 안에서 바로 처리할 수 있습니다.

## 설치 방법
`dist/aigis-1.5.0.zip`을 다운로드하거나 빌드한 뒤, QGIS → *플러그인 → 플러그인 관리 및 설치 → ZIP으로 설치*에서 **AIGIS**를 활성화하세요.

## 사용 방법
- QGIS 툴바 또는 **Print Layout Designer** 툴바의 **AIGIS** 아이콘을 클릭하세요(동일한 백엔드, 대화 기록, 활성 레이아웃 및 Atlas 컨텍스트를 공유합니다).
- 입력창에 `@`를 입력해 불러온 레이어를 자동 완성하고, `Ctrl+V`로 스크린샷을 붙여넣으세요(이미지나 첨부 칩을 클릭하면 전체 크기로 미리보기 가능). 하단의 동적 컨텍스트 창 표시기와 **Compact** 버튼으로 긴 대화를 요약할 수 있습니다.
- **Local Agent CLI**, 개인 API 키, 오프라인 **Ollama**(`http://localhost:11434/v1`) 간 전환 시 활성 기록에서 자동으로 **Context Handoff**가 이어지며, 상단의 **Report a Bug** 메뉴로 GitHub 이슈를 열거나 **Copy Debug Info**를 복사할 수 있습니다.
- **Settings**에서 **Users**(`memory.md` 프로필), **Light/Dark** 테마, **13개 UI 언어**, **8개 주제의 접이식 도움말(Help)**을 관리하세요.

---
[← Back to main README](../../README.md) · **Author:** [APT.Spaces](https://github.com/apt-spaces) · **License:** GPL-3.0
