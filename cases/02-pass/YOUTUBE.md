# Вторая серия на YouTube

Что ставить у ролика `out/02-pass/film/episode.mp4` (27:52) при выкладке: плейлист Season 01, вторым. Чистовик и субтитры собраны 19.12.2026, владелец посмотрел их целиком. Главы — сцены до вызова зрителю, дальше одна глава до конца, как у первой серии: развязку не пролистают по главам.

## Названия и обложки

Три пары для A/B-теста (`cases/README.md`, принцип 18). Обложки нарисовал владелец, они лежат в `out/02-pass/`. Названия подобраны к ним так, чтобы дополнять, а не повторять слова на картинке. Порядок — порядок загрузки: при ничьей YouTube оставит первую, первым ставим «Вызов».

| Вариант | Обложка | Название |
|---|---|---|
| Вызов | `out/02-pass/cover_b.png` — девять человек за столом, EVERYONE LIED | No One Left the Inn. One of Them Is the Killer |
| Жанр | `out/02-pass/cover_a.png` — Лазар, бар и дверь в номер, WHO KILLED THE BRIDE? | 1930s British Murder Mystery in the Lake District \| Detective Audio Drama |
| История | `out/02-pass/cover_c.png` — ключ на столе и открытая дверь, LOCKED ROOM MURDER | The Wedding That Never Was |

Названия «Вызова» и «Истории» — набросок из бэклога, к обложкам подходят без правки. Ни одно название и ни одна глава не указывают на голос, дверь и вопрос «кому?» (`CASE.md`, владелец, 16.12.2026). Обещания подтверждаются в первые 17 секунд серии: «There were nine of us at dinner. In the morning one of us lay with a knife in the chest, in a suite that had been locked from the inside.» Слова «Жанра» — из подсказок поиска YouTube 19.12.2026: british murder mystery, british detective audio drama. Подсказки на «1930s british murder mystery» нет, «1930s» стоит по образцу первой серии.

Что поправить до загрузки:

- **«Вызов»: плашка с длиной ролика закрывает «D» в LIED.** В колонке рядом с видео читается «EVERYONE LIE…». Слова нужно увести левее: справа под плашку уходит 17 % ширины (`cover.badge` в `tools/config.yaml`). У «Истории» плашка встаёт вплотную под MURDER, но слово читается. Проверено на миниатюре в 275 точек с плашкой «27:52».
- **Дверь на обложках «Жанра» и «Истории».** Открытая дверь в номер стоит на обеих, а по `CASE.md` обложка на дверь не указывает. С другой стороны, с 18.12.2026 серия сама начинается с запертого номера и открытой двери (принцип 19), а тайна — голос за ней, его на обложках нет. Решает владелец.
- **Обложка «Жанра» — в двух вариантах:** `cover_a.png` с бокалом и `cover_a_1.png` без него, штрих грубее. Нужно выбрать одну.
- **Размер файлов.** Все обложки — PNG по 2,5–3 МБ. Обложки первой серии были JPG по 0,4–0,6 МБ; если YouTube не примет PNG такого размера, понадобится JPG.

## Описание

Время глав — начала сцен в `out/02-pass/timeline.json`; «Your Turn» — первое слово реплики «Now you have everything I had». Две главы названы не так, как сцены: девятая — «Lord Ellerby», а не «The Will»: в списке глав завещание до просмотра указывало бы на мотив убийцы; десятая — «Headlights», а не «The Question»: глава не должна указывать на вопрос Киры. Сцена 10 кончается фарами полиции на дороге. Глав по правилам YouTube не меньше трёх, первая — с 0:00, каждая не короче 10 секунд.

```
A 1930s British murder mystery audio drama you can solve yourself.

The Lake District, February 1933. A blizzard has closed the pass, and nine people sit down to dinner at the inn at the very top. Tomorrow at noon, in that same room, the rich and sharp-tongued Augusta Marsden is to marry Lord Ellerby, a gentle, ageing widower. By morning she is dead in their suite, with a knife from last night's table in her chest. The suite was locked from the inside, and the key was still in the room. And the jewels he gave her at dinner are gone.

Nobody can leave, and the police can't get up the pass before evening. Lazar Vidak, a Serbian private detective who came up, he says, for the snow, has one day to find the killer. Kira Svetlova, his photographer, was at that table too.

Every clue Lazar has, you have too. Just before the end, he stops and gives you the floor: pause the video and name the killer before he does. Leave your answer in the comments.

0:00 Dinner
4:21 The Bar
5:48 Morning
7:10 Statements
13:02 The Watch
14:39 The Earring
16:53 The Knife
19:19 The Last Name
20:37 Lord Ellerby
22:17 Headlights
23:16 Your Turn

Case 2 of Season 1. Every case stands on its own.

All characters and events are fictional.
Sound effects: Zvukipro.com

#mystery #whodunit #detective
```

Источник Zvukipro.com указан потому, что сайт просит указывать его при публикации (`series/sounds.yaml`, `murmur`: гул за столом в сцене 1). Остальные звуки — Freesound с Creative Commons 0 и фонотека YouTube без атрибуции; указание автора им не нужно. Первые три хештега YouTube показывает над названием.

## Теги

```
murder mystery, whodunit, can you solve it, solve the murder, locked room mystery, british murder mystery, british detective audio drama, detective story, noir mystery, 1930s England, Lake District, Lazar Vidak, Detective Vidak, audio drama, crime puzzle
```

## Настройки загрузки

| Поле | Значение |
|---|---|
| Обложка | вариант «Вызов», остальные две — в A/B-тест; ставится только с канала, подтверждённого по телефону |
| Субтитры | «Субтитры» → English → «Загрузить файл» → «С временными кодами» → `out/02-pass/film/episode.en.srt`; затем «Добавить язык» → Russian → тем же путём `out/02-pass/film/episode.ru.srt` |
| Плейлист | Season 01, вторым — описание в `channel/CHANNEL.md`, раздел «Плейлисты» |
| Аудитория | «Нет, это видео не для детей» |
| Изменённый контент | «Нет»: рисунки, клон своего голоса у Лазара и вымышленные голоса библиотеки ElevenLabs не выдают себя за настоящих людей и события (BACKLOG 7) |
| Язык видео и субтитров | английский |
| Категория | «Фильмы и анимация» |
| Автоматические главы | снять галочку «Разрешить автоматические главы»: главы заданы в описании |
| Комментарии | открыты: перед развязкой Лазар просит ответить в комментариях |
