# Первая серия на YouTube

Что стоит у ролика `out/01-london/film/episode.mp4` на YouTube: владелец выложил его 14.12.2026 в плейлист Season 01. Название сменил владелец после выхода: «Can You Solve It?» в нём повторяло пометку обложки, теперь вместо вызова — номер серии (записано 16.12.2026). Главы выбрал владелец 13.12.2026. Главы — сцены до вызова зрителю, дальше одна глава до конца, чтобы развязку не пролистали по главам. Глава сцены 8 называется не по сцене, а «The Nicknames»: «Dahlia» в списке глав выдавало прозвище до просмотра (владелец, 14.12.2026).

## Названия и обложки

Три пары для A/B-теста (`cases/README.md`, принцип 18), собраны 16.12.2026 из `cover.yaml`. Порядок — порядок загрузки: при ничьей YouTube оставит первую. До теста у ролика стояло «Murder in a House of Ill Repute | Episode 01» с первой обложкой.

| Вариант | Обложка | Название |
|---|---|---|
| Вызов | `out/01-london/film/cover-challenge.jpg` | Five People Saw Him Last. All Five Swear He Was Alive |
| Жанр | `out/01-london/film/cover-genre.jpg` | 1930s British Murder Mystery in London \| Detective Audio Drama |
| История | `out/01-london/film/cover-story.jpg` | Murder in a House of Ill Repute |

Тест запущен владельцем 16.12.2026, идёт до двух недель — примерно до 30.12.2026; до его конца название и обложку не менять. Итога ещё нет.

В тесте стоят обложки, где слова ещё не обходят плашку с длиной ролика: в колонке рядом с видео она закрывает конец слова KILLER. `cover` с 16.12.2026 рисует их левее, поэтому до конца теста команду для этой серии не запускать: файлы разойдутся с тем, что на YouTube. Победит «Вызов» — собрать заново и заменить.

## Описание

Время глав — начала сцен в `out/01-london/timeline.json`, вызов — первое слово реплики «Now you have everything I had». Глав по правилам YouTube нужно не меньше трёх, первая — с 0:00, каждая не короче 10 секунд.

```
A 1930s British murder mystery audio drama you can solve yourself.

London, February 1933. Once a week, the bookmaker Jimmy Rook rents a room upstairs at Mrs Dove's. Tonight is his last night there: he is selling his book of debts and taking his sick wife to the sea. By ten o'clock, he is dead.

Five people went up to see him that evening. All five swear he was alive when they left. Lazar Vidak, a Serbian private detective who lives two streets away, has one night to find out which of them is lying. Kira Svetlova takes the photographs.

Every clue Lazar has, you have too. Just before the end, he stops and gives you the floor: pause the video and name the killer before he does. Leave your answer in the comments.

0:00 The Scream
0:59 The Evening
6:14 A Stranger
7:00 The Room
8:35 Hands
10:57 The Book
12:06 A Convenient Truth
13:34 The Nicknames
15:24 Line Three
16:16 Your Turn

Case 1 of Season 1. Every case stands on its own.

All characters and events are fictional.
Sound effects: Zvukipro.com

#mystery #whodunit #detective
```

Источник звука Zvukipro.com указан потому, что сайт просит указывать его при публикации (`series/sounds.yaml`, `phone-voice`); остальным звукам и музыке указание автора не нужно. Первые три хештега YouTube показывает над названием.

## Теги

```
murder mystery, whodunit, can you solve it, solve the murder, detective story, noir mystery, 1930s London, British detective, Lazar Vidak, Detective Vidak, audio drama, crime puzzle
```

## Показатели

| Дата | Показы | CTR | Что стояло |
|---|---|---|---|
| 16.12.2026 | 625 | 5,1 % | обложка «Вызов»; название за это время сменилось |

На ролик шла и небольшая реклама, 100 динаров; сколько просмотров она дала, по этим числам не видно.

**Удержание, 16.12.2026.** Средняя длительность просмотра — 2:57, средний процент — 13,2 %. Снято с графика, приблизительно; сколько за ним зрителей и сколько пришло с рекламы, неизвестно:

| Время | Смотрят | Что звучит |
|---|---|---|
| 0:13 | 72 % | туман в Лондоне |
| 0:28 | 49 % | крик и Хейл позади, первое имя убитого |
| 0:50 | около 40 % | «Four of them were telling the truth» — сама загадка |
| 1:20 | 29 % | дом миссис Дав, кто такой Джимми |
| 2:15 | 21 % | билеты и книга долгов |
| 7:28 | 10 % | |
| 22:23 | 5 % | конец |

Половина уходит раньше, чем узнаёт, что кто-то убит. Из дошедших до восьмой минуты половина досматривает до конца.

## Настройки загрузки

| Поле | Значение |
|---|---|
| Обложка | `out/01-london/film/cover-challenge.jpg`, остальные — в A/B-тест; ставится только с канала, подтверждённого по телефону |
| Субтитры | `out/01-london/film/episode.en.srt`: «Субтитры» → English → «Загрузить файл» → «С временными кодами» |
| Плейлист | Season 01 — описание в `channel/CHANNEL.md`, раздел «Плейлисты» |
| Аудитория | «Нет, это видео не для детей» |
| Изменённый контент | «Нет»: рисунки и клон своего голоса метки не требуют (BACKLOG 7) |
| Язык видео и субтитров | английский |
| Категория | «Фильмы и анимация» |
| Автоматические главы | снять галочку «Разрешить автоматические главы»: главы заданы в описании |
