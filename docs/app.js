/*
 * Telegram Mini App «Напоминалки» — клиентская логика.
 *
 * Модули (в одном файле для простоты деплоя без бандлера):
 *   - Tabs      — переключение вкладок (Создать / Настройки / О боте)
 *   - Calendar  — собственная сетка месяца (без нативного <input type="date">)
 *   - TimePicker — пара колёс «час/минута» с авто-кэрри и quick-chip'ами
 *   - CreateForm — собирает результат и шлёт боту через sendData
 *   - Settings   — изменение интервала повторов (kind=set_repeat_interval)
 *
 * Связь с ботом — через Telegram.WebApp.sendData(json). Никакого HTTP-API.
 */

(function () {
    'use strict';

    const tg = window.Telegram && window.Telegram.WebApp;
    const isInTelegram = Boolean(tg && (tg.initData || tg.initDataUnsafe));

    if (tg) {
        try { tg.ready(); } catch (_) {}
        try { tg.expand(); } catch (_) {}
        // Сообщаем Telegram, что хотим закрытие подтверждать (если внесены
        // изменения) — мы не используем, но без этого вызова clientHash на
        // свежих клиентах иногда логирует warning.
        try { tg.enableClosingConfirmation(); tg.disableClosingConfirmation(); } catch (_) {}
    }

    /* =========================================================
     *                       Утилиты
     * ========================================================= */

    const $  = (sel, root = document) => root.querySelector(sel);
    const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

    const pad2 = (n) => String(n).padStart(2, '0');
    const sameDay = (a, b) =>
        a.getFullYear() === b.getFullYear() &&
        a.getMonth()   === b.getMonth() &&
        a.getDate()    === b.getDate();

    const MONTH_NAMES = [
        'январь', 'февраль', 'март', 'апрель', 'май', 'июнь',
        'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь',
    ];

    function getQueryParam(name) {
        try { return new URL(location.href).searchParams.get(name); }
        catch (_) { return null; }
    }

    /* =========================================================
     *                     Tabs (нав. вкладки)
     * ========================================================= */

    const Tabs = (() => {
        const screens = $$('.screen');
        const tabs    = $$('.tabbar .tab');
        const titleEl = $('#appbar-title');
        const subEl   = $('#appbar-sub');

        const META = {
            create:   { title: 'Новое напоминание', sub: 'Когда напомнить?' },
            settings: { title: 'Настройки',          sub: 'Повторы непрочитанных' },
            info:     { title: 'О боте',             sub: 'Как пользоваться' },
        };

        function activate(name) {
            screens.forEach((s) => {
                s.dataset.active = (s.dataset.screen === name) ? 'true' : 'false';
            });
            tabs.forEach((t) => {
                t.dataset.active = (t.dataset.target === name) ? 'true' : 'false';
            });
            const meta = META[name] || META.create;
            titleEl.textContent = meta.title;
            subEl.textContent   = meta.sub;
            // Прокручиваем к началу страницы при смене таба — на длинных
            // экранах иначе пользователь оказывается «в середине».
            window.scrollTo({ top: 0, behavior: 'smooth' });
        }

        tabs.forEach((t) => t.addEventListener('click', () => activate(t.dataset.target)));

        // Активируем дефолтный экран.
        activate('create');

        return { activate };
    })();

    /* =========================================================
     *                       Calendar
     * ========================================================= */

    const Calendar = (() => {
        const grid    = $('#cal-grid');
        const titleEl = $('#cal-title');
        const prevBtn = $('#cal-prev');
        const nextBtn = $('#cal-next');

        const today = new Date();
        today.setHours(0, 0, 0, 0);

        // По умолчанию выбираем «сегодня».
        let selected = new Date(today);
        // Текущий просматриваемый месяц — храним как первое число месяца.
        let view = new Date(today.getFullYear(), today.getMonth(), 1);

        function render() {
            // Заголовок «Январь 2026», первая буква в верхнем регистре.
            const monthName = MONTH_NAMES[view.getMonth()];
            const cap = monthName.charAt(0).toUpperCase() + monthName.slice(1);
            titleEl.textContent = `${cap} ${view.getFullYear()}`;

            // Ставим первый день недели = понедельник (Telegram-аудитория RU).
            // JS getDay(): 0=вс,1=пн,...,6=сб. Преобразуем в 0=пн..6=вс.
            const firstWeekday = (new Date(view.getFullYear(), view.getMonth(), 1).getDay() + 6) % 7;
            const daysInMonth  = new Date(view.getFullYear(), view.getMonth() + 1, 0).getDate();
            const daysPrev     = new Date(view.getFullYear(), view.getMonth(), 0).getDate();

            grid.innerHTML = '';

            // Заполняем 6 строк по 7 ячеек = 42 ячейки.
            for (let i = 0; i < 42; i++) {
                let day, month, year, otherMonth = false;
                if (i < firstWeekday) {
                    // Хвост предыдущего месяца.
                    day = daysPrev - firstWeekday + 1 + i;
                    const prev = new Date(view.getFullYear(), view.getMonth() - 1, 1);
                    month = prev.getMonth();
                    year  = prev.getFullYear();
                    otherMonth = true;
                } else if (i < firstWeekday + daysInMonth) {
                    day = i - firstWeekday + 1;
                    month = view.getMonth();
                    year  = view.getFullYear();
                } else {
                    day = i - firstWeekday - daysInMonth + 1;
                    const next = new Date(view.getFullYear(), view.getMonth() + 1, 1);
                    month = next.getMonth();
                    year  = next.getFullYear();
                    otherMonth = true;
                }

                const cellDate = new Date(year, month, day);
                cellDate.setHours(0, 0, 0, 0);

                const cell = document.createElement('button');
                cell.type = 'button';
                cell.className = 'cal-day';
                cell.textContent = day;
                if (otherMonth)               cell.dataset.otherMonth = 'true';
                if (cellDate < today)         cell.dataset.disabled   = 'true';
                if (sameDay(cellDate, today)) cell.dataset.today      = 'true';
                if (sameDay(cellDate, selected)) cell.dataset.selected = 'true';

                cell.addEventListener('click', () => {
                    if (cell.dataset.disabled === 'true') return;
                    selected = new Date(cellDate);
                    // Если кликнули на «соседний месяц» — переключаемся на него.
                    if (otherMonth) {
                        view = new Date(year, month, 1);
                    }
                    render();
                });

                grid.appendChild(cell);
            }
        }

        prevBtn.addEventListener('click', () => {
            view = new Date(view.getFullYear(), view.getMonth() - 1, 1);
            render();
        });
        nextBtn.addEventListener('click', () => {
            view = new Date(view.getFullYear(), view.getMonth() + 1, 1);
            render();
        });

        render();

        return {
            getDate: () => new Date(selected),
            setDate: (d) => {
                selected = new Date(d);
                selected.setHours(0, 0, 0, 0);
                view = new Date(selected.getFullYear(), selected.getMonth(), 1);
                render();
            },
        };
    })();

    /* =========================================================
     *                       Time Picker
     * ========================================================= */

    const TimePicker = (() => {
        const hourEl = $('#t-hour');
        const minEl  = $('#t-min');
        const hint   = $('#time-hint');

        // Дефолт: ближайшие округлённые 5 минут от now+5min.
        const init = new Date();
        init.setMinutes(init.getMinutes() + 5);
        init.setMinutes(Math.ceil(init.getMinutes() / 5) * 5);

        let hour = init.getHours();
        let min  = init.getMinutes() % 60;

        function bump(el) {
            el.classList.remove('bumped');
            // Перезапуск анимации требует force-reflow.
            void el.offsetWidth;
            el.classList.add('bumped');
        }

        function render() {
            hourEl.textContent = pad2(hour);
            minEl.textContent  = pad2(min);
            updateHint();
        }

        function updateHint() {
            // Показываем человекочитаемую разницу с now (если выбран сегодняшний день).
            const date = Calendar.getDate();
            date.setHours(hour, min, 0, 0);
            const diffMs = date.getTime() - Date.now();
            if (diffMs <= 0) {
                hint.textContent = '⚠️ в прошлом';
                hint.style.color = 'var(--destructive)';
                return;
            }
            hint.style.color = 'var(--hint)';
            const diffMin = Math.round(diffMs / 60000);
            if (diffMin < 60) {
                hint.textContent = `через ${diffMin} мин`;
            } else if (diffMin < 60 * 24) {
                const h = Math.floor(diffMin / 60);
                const m = diffMin % 60;
                hint.textContent = m
                    ? `через ${h} ч ${m} мин`
                    : `через ${h} ч`;
            } else {
                const d = Math.floor(diffMin / (60 * 24));
                hint.textContent = `через ${d} дн.`;
            }
        }

        function adjust(field, delta) {
            if (field === 'hour') {
                hour = (hour + delta + 24) % 24;
                bump(hourEl);
            } else {
                // Минуты крутим шагом 1, но через ▲▼ — шагом 5 для удобства.
                min = (min + delta + 60) % 60;
                bump(minEl);
            }
            render();
        }

        $('#t-hour-up').addEventListener('click',   () => adjust('hour', +1));
        $('#t-hour-down').addEventListener('click', () => adjust('hour', -1));
        $('#t-min-up').addEventListener('click',    () => adjust('min',  +5));
        $('#t-min-down').addEventListener('click',  () => adjust('min',  -5));

        // Обновляем подпись «через N минут» каждые 30 сек.
        setInterval(updateHint, 30_000);

        // Quick-chips. Генерируем динамически от «сейчас», чтобы кнопки были
        // полезны, а не случайны.
        const chipsEl = $('#quick-chips');
        function buildChips() {
            const now = new Date();
            const items = [
                {
                    label: 'через 15 мин',
                    when:  () => new Date(Date.now() + 15 * 60_000),
                },
                {
                    label: 'через 1 час',
                    when:  () => new Date(Date.now() + 60 * 60_000),
                },
                {
                    label: 'через 3 часа',
                    when:  () => new Date(Date.now() + 3 * 60 * 60_000),
                },
                {
                    label: 'сегодня в 21:00',
                    when:  () => {
                        const d = new Date();
                        d.setHours(21, 0, 0, 0);
                        return d;
                    },
                    available: () => {
                        const d = new Date();
                        return d.getHours() < 21;
                    },
                },
                {
                    label: 'завтра в 09:00',
                    when:  () => {
                        const d = new Date();
                        d.setDate(d.getDate() + 1);
                        d.setHours(9, 0, 0, 0);
                        return d;
                    },
                },
                {
                    label: 'завтра в 20:00',
                    when:  () => {
                        const d = new Date();
                        d.setDate(d.getDate() + 1);
                        d.setHours(20, 0, 0, 0);
                        return d;
                    },
                },
            ];
            chipsEl.innerHTML = '';
            for (const item of items) {
                if (item.available && !item.available()) continue;
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'chip';
                btn.textContent = item.label;
                btn.addEventListener('click', () => {
                    const dt = item.when();
                    Calendar.setDate(dt);
                    hour = dt.getHours();
                    min  = dt.getMinutes();
                    render();
                    bump(hourEl);
                    bump(minEl);
                });
                chipsEl.appendChild(btn);
            }
        }
        buildChips();

        render();

        return {
            getHour: () => hour,
            getMin:  () => min,
        };
    })();

    /* =========================================================
     *                     Create Form
     * ========================================================= */

    const CreateForm = (() => {
        const textEl    = $('#text');
        const counter   = $('#counter');
        const errorEl   = $('#error');
        const submitEl  = $('#submit');

        function showError(msg) {
            errorEl.textContent = msg;
            errorEl.hidden = false;
            // Перезапуск shake-анимации.
            errorEl.style.animation = 'none';
            void errorEl.offsetWidth;
            errorEl.style.animation = '';
        }
        function hideError() { errorEl.hidden = true; }

        textEl.addEventListener('input', () => {
            counter.textContent = String(textEl.value.length);
        });

        submitEl.addEventListener('click', (event) => {
            // Ripple.
            const r = submitEl.getBoundingClientRect();
            submitEl.style.setProperty('--mx', `${event.clientX - r.left}px`);
            submitEl.style.setProperty('--my', `${event.clientY - r.top}px`);
            submitEl.classList.remove('ripple');
            void submitEl.offsetWidth;
            submitEl.classList.add('ripple');

            hideError();

            const date = Calendar.getDate();
            const hour = TimePicker.getHour();
            const min  = TimePicker.getMin();
            const text = textEl.value.trim();

            if (!text) {
                showError('Текст напоминания не может быть пустым.');
                return;
            }
            if (text.length > 1000) {
                showError(`Текст слишком длинный (${text.length}/1000).`);
                return;
            }

            const target = new Date(date);
            target.setHours(hour, min, 0, 0);
            if (target.getTime() <= Date.now()) {
                showError('Время уже в прошлом — выберите будущее.');
                return;
            }

            const payload = {
                v: 1,
                kind: 'add_reminder',
                date: `${target.getFullYear()}-${pad2(target.getMonth() + 1)}-${pad2(target.getDate())}`,
                time: `${pad2(hour)}:${pad2(min)}`,
                text: text,
                client_iso: target.toISOString(),
            };

            sendAndExit(payload, 'Напоминание создано');
        });
    })();

    /* =========================================================
     *                       Settings
     * ========================================================= */

    const Settings = (() => {
        const input  = $('#repeat-input');
        const chipsEl = $('#repeat-chips');
        const errorEl = $('#settings-error');
        const saveBtn = $('#settings-save');

        // Предзагрузка из ?repeat=N (бот добавляет к URL текущий интервал).
        const fromUrl = parseInt(getQueryParam('repeat') || '', 10);
        const initVal = Number.isFinite(fromUrl) && fromUrl >= 0 && fromUrl <= 1440
            ? fromUrl
            : 5;
        input.value = String(initVal);

        function reflectChips(value) {
            $$('#repeat-chips .chip').forEach((c) => {
                c.dataset.active = (Number(c.dataset.repeat) === Number(value)) ? 'true' : 'false';
            });
        }
        reflectChips(initVal);

        chipsEl.addEventListener('click', (e) => {
            const target = e.target;
            if (!(target instanceof HTMLElement) || !target.classList.contains('chip')) return;
            const v = Number(target.dataset.repeat);
            input.value = String(v);
            reflectChips(v);
            errorEl.hidden = true;
        });

        input.addEventListener('input', () => {
            const v = parseInt(input.value, 10);
            reflectChips(Number.isFinite(v) ? v : -1);
            errorEl.hidden = true;
        });

        saveBtn.addEventListener('click', (event) => {
            // Ripple.
            const r = saveBtn.getBoundingClientRect();
            saveBtn.style.setProperty('--mx', `${event.clientX - r.left}px`);
            saveBtn.style.setProperty('--my', `${event.clientY - r.top}px`);
            saveBtn.classList.remove('ripple');
            void saveBtn.offsetWidth;
            saveBtn.classList.add('ripple');

            errorEl.hidden = true;
            const v = parseInt(input.value, 10);
            if (!Number.isFinite(v) || v < 0 || v > 1440) {
                errorEl.textContent = 'Значение должно быть от 0 до 1440 (0 = не повторять).';
                errorEl.hidden = false;
                return;
            }
            sendAndExit(
                { v: 1, kind: 'set_repeat_interval', minutes: v },
                v === 0 ? 'Повторы выключены' : `Повтор каждые ${v} мин`,
            );
        });
    })();

    /* =========================================================
     *                  Отправка боту + закрытие
     * ========================================================= */

    function sendAndExit(payload, successTitle) {
        const json = JSON.stringify(payload);

        if (!isInTelegram) {
            // Дев-режим: не падаем, показываем тестовый экран.
            showSuccess('Тест без Telegram', `Бот получил бы: ${json}`);
            return;
        }

        // Тактильная отдача, если поддерживается.
        try { tg.HapticFeedback && tg.HapticFeedback.notificationOccurred('success'); } catch (_) {}

        try {
            tg.sendData(json);
        } catch (e) {
            showSuccess('Не удалось отправить', String(e));
            return;
        }

        showSuccess(successTitle, 'Возвращаемся в чат…');
        // Telegram сам закроет WebApp после sendData(), но подстрахуемся:
        // некоторые клиенты этого не делают (особенно desktop).
        setTimeout(() => { try { tg.close(); } catch (_) {} }, 600);
    }

    function showSuccess(title, sub) {
        const ovl = $('#success');
        $('#success-title').textContent = title;
        $('#success-sub').textContent   = sub;
        ovl.hidden = false;
    }
})();
