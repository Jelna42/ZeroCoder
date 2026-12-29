# Playwright MCP

Playwright MCP от Microsoft управляет браузером и помогает проверять страницы сайта.

## Подключение

Пример настройки в .codex/config.toml для Windows:

    [mcp_servers.playwright]
    command = "npx.cmd"
    args = ["-y", "@playwright/mcp@latest"]

Для настройки на втором ПК с Windows установи [Node.js](https://nodejs.org/). Стандартный установщик включает npm и npx. Команда npx.cmd в примере запускает пакет Playwright MCP. Добавь эту секцию в конфигурацию доверенного проекта и проверь запуск в новой сессии Codex. При первом запуске пакет загружается из npm. Для работы браузера могут понадобиться дополнительные компоненты.

[Документация Microsoft](https://github.com/microsoft/playwright-mcp)