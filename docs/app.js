/*
 * Логика мини-приложения «создать напоминание».
 *
 * Поток:
 *   1. Пользователь жмёт кнопку Reply-Keyboard в Telegram.
 *   2. Telegram открывает этот index.html во вьюшке поверх чата.
 *   3. Пользователь заполняет дату/время/текст.
 *   4. По «Создать» отправляем JSON в бот через Telegram.WebApp.sendData()
 *      и закрываемся. На стороне бота это приходит как обычное сообщение
 *      с message.web_app_data.
 *
 * sendData() работает только если WebApp был открыт через KeyboardButton
 * (а не inline или MenuButton) — так делает /app в боте.
 */

(function () {
    'use strict';

    // tg-объект инжектится скриптом telegram-web-app.js. Если открыли
    // index.html в обычном браузере — он отсутствует, эмулируем заглушку,
    // чтобы можно было хотя бы проверить вёрстку.
    const tg = window.Telegram && window.Telegram.WebApp;
    const isInTelegram = Boolean(tg && tg.initData);

    if (tg) {
        try {
            tg.ready();
            tg.expand();
        } catch (_) { /* старые клиенты могут не поддерживать */ }
    }

    // ---------- DOM ----------
    const form     = document.getElementById('form');
    const dateEl   = document.getElementById('date');
    const timeEl   = document.getElementById('time');
    const textEl   = document.getElementById('text');
    const errorEl  = document.getElementById('error');
    const submitEl = document.getElementById('submit');
    const cancelEl = document.getElementById('cancel');
    const counter  = document.getElementById('counter');

    // Дефолтная дата/время = сейчас + 5 минут (округлённо до минуты).
    const now = new Date();
    now.setSeconds(0, 0);
    now.setMinutes(now.getMinutes() + 5);
    dateEl.value = formatDate(now);
    timeEl.value = formatTime(now);
    // На некоторых клиентах нужен min, чтобы пользователь не выбрал прошлое.
    dateEl.min = formatDate(new Date());

    // ---------- Счётчик символов ----------
    const updateCounter = () => { counter.textContent = String(textEl.value.length); };
    textEl.addEventListener('input', updateCounter);
    updateCounter();

    // ---------- Валидация и отправка ----------
    function showError(msg) {
        errorEl.textContent = msg;
        errorEl.hidden = false;
    }
    function hideError() { errorEl.hidden = true; }

    cancelEl.addEventListener('click', () => {
        if (tg) tg.close();
        else window.history.length > 1 ? window.history.back() : window.close();
    });

    form.addEventListener('submit', (event) => {
        event.preventDefault();
        hideError();

        const date = dateEl.value;
        const time = timeEl.value;
        const text = textEl.value.trim();

        if (!date || !time) {
            showError('Заполните дату и время.');
            return;
        }
        if (!text) {
            showError('Текст напоминания не может быть пустым.');
            return;
        }
        if (text.length > 1000) {
            showError('Текст не должен быть длиннее 1000 символов.');
            return;
        }

        // Локальная (в TZ устройства) дата/время. Бот сам приведёт к UTC,
        // используя свою BOT_TZ — пользователь обычно вводит в той же зоне.
        // Дополнительно отправим offset устройства, бот может в будущем
        // использовать его для разрешения неоднозначности.
        const dt = new Date(`${date}T${time}`);
        if (isNaN(dt.getTime())) {
            showError('Не удалось разобрать дату/время.');
            return;
        }
        if (dt.getTime() <= Date.now()) {
            showError('Время напоминания должно быть в будущем.');
            return;
        }

        const payload = {
            v: 1,
            kind: 'add_reminder',
            date: date,
            time: time,
            text: text,
            client_iso: dt.toISOString(),
            tz_offset_min: -dt.getTimezoneOffset(),
        };
        const json = JSON.stringify(payload);

        if (!isInTelegram) {
            showError('Откройте мини-приложение из чата с ботом — иначе ' +
                      'отправить данные некуда. (Полученные данные: ' + json + ')');
            return;
        }

        submitEl.disabled = true;
        try {
            tg.sendData(json);
            // tg.sendData() сам закрывает мини-апку, но на всякий случай
            // подстрахуемся через 100 мс — некоторые клиенты этого не делают.
            setTimeout(() => { try { tg.close(); } catch (_) {} }, 100);
        } catch (e) {
            submitEl.disabled = false;
            showError('Не удалось отправить данные: ' + e);
        }
    });

    // ---------- Утилиты ----------
    function pad(n) { return String(n).padStart(2, '0'); }
    function formatDate(d) {
        return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
    }
    function formatTime(d) {
        return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
    }
})();
