# Guia rápido do AIGIS (v1.5.0)

O AIGIS é um plugin de IA de código aberto criado pela **APT.Spaces** para o **QGIS 3.40–3.44+** (compatível com Qt5 e Qt6). Com ele, você inspeciona camadas usando autocompletar `@mention`, executa ferramentas do Processing, adiciona mapas base, baixa dados do OpenStreetMap, consulta GeoPackage ou PostGIS com SQL, trabalha direto no Print Layout Designer e salva suas preferências em perfis multiusuário `memory.md`.

## Instalação
Baixe ou gere `dist/aigis-1.5.0.zip`, abra o QGIS → *Complementos → Gerenciar e Instalar Complementos → Instalar a partir de um ZIP* e ative o **AIGIS**.

## Como usar
- Clique no ícone do **AIGIS** na barra de ferramentas do QGIS ou na barra do **Print Layout Designer** — os dois painéis compartilham o mesmo backend, histórico e contexto ativo de layout e Atlas.
- Digite `@` na caixa de chat para autocompletar camadas carregadas, cole capturas de tela com `Ctrl+V` (clique em qualquer imagem ou anexo para abrir a prévia em tamanho real) e acompanhe o indicador dinâmico da janela de contexto com o botão **Compact** para resumir conversas longas.
- Alterne de serviço quando quiser (**Local Agent CLI**, API key própria ou **Ollama** offline em `http://localhost:11434/v1`) com **Context Handoff** automático a partir do histórico ativo, e use o menu **Report a Bug** no cabeçalho para abrir uma issue no GitHub ou usar **Copy Debug Info**.
- Abra **Settings** para gerenciar perfis em **Users** (`memory.md`), temas **Light/Dark**, **13 idiomas** de interface e a aba **Help com 8 tópicos recolhíveis**.

---
[← Back to main README](../../README.md) · **Author:** [APT.Spaces](https://github.com/apt-spaces) · **License:** GPL-3.0
