# Экспорт «Зомби Фермы» — инструкция для разработчика

Документ для того, кто будет делать отдельный сайт «Зомби Фермы». Читать код сайта «Критики Steam» для этого не нужно.

## 1. Что это за коллекция

**Рубрика «Сюрреализм» и вселенная «Зомби Ферма» — одна и та же коллекция.**

Публикация входит в экспорт тогда и только тогда, когда у неё есть рубричный хэштег `#Сюрреализм` (ключ рубрики `сюрреализм`). Тексты не анализируются по смыслу, названия не проверяются, других признаков нет.

На момент подготовки в рубрике 132 публикации: 128 из ВКонтакте и 4 из Telegram. Все они остаются на сайте «Критики Steam» (`https://criticssteam.github.io/rubric/сюрреализм.html`), экспорт их только копирует.

## 2. Как запустить экспорт

Нужны Python 3.9+, `beautifulsoup4` и `Pillow` (`pip install beautifulsoup4 pillow`), а также клон репозитория `CriticsSteam/CriticsSteam.github.io` вместе с папкой `img/`.

```bash
cd CriticsSteam.github.io
python3 tools/export_zombie_farm.py                    # только JSON  -> exports/zombie-farm/
python3 tools/export_zombie_farm.py --with-media       # JSON + копии медиа -> exports/zombie-farm/media/
python3 tools/export_zombie_farm.py --zip ~/zombie-farm.zip   # переносимый ZIP-пакет
python3 tools/export_zombie_farm.py --check            # проверка уже сделанного экспорта
```

Скрипт сам вызывает генератор сайта `tools/build.py` в режиме «только прочитать данные» (`CS_DUMP_ARCH`). Поэтому в экспорт попадают ровно те данные, что и на сайте: с теми же исправлениями импорта Telegram и той же классификацией рубрик. Страницы сайта при экспорте не перезаписываются.

## 3. Где лежит результат

| Что | Где | В git? |
|---|---|---|
| `zombie-farm.json`, все публикации | `exports/zombie-farm/zombie-farm.json` | да |
| `manifest.json`, список ID и контрольные суммы медиа | `exports/zombie-farm/manifest.json` | да |
| копии изображений | `exports/zombie-farm/media/img/...` | нет (`.gitignore`) |
| ZIP-пакет | путь из `--zip` | нет |

Медиа не хранятся в репозитории второй раз: оригиналы лежат в `img/` сайта, а скрипт копирует их в пакет. Файлы в `img/` при этом не трогаются и не перемещаются.

Структура ZIP:

```
zombie-farm/
  zombie-farm.json
  manifest.json
  ZOMBIE_FARM_EXPORT_GUIDE.md
  media/img/vk/773_0.webp
  media/img/vk/773_0t.webp
  media/img/tg/587_0.webp
  ...
```

## 4. Формат JSON

`zombie-farm.json` записан в UTF-8:

```jsonc
{
  "schema": "zombie-farm-export/1",
  "collection": "Зомби Ферма",
  "rubric": "Сюрреализм",
  "rubric_key": "сюрреализм",
  "rule": "Все публикации с рубрикой #Сюрреализм…",
  "source_site": "https://criticssteam.github.io",
  "archive_last_post_date": "2026-11-…",  // дата последнего поста архива; от неё зависит версия выгрузки
  "count": 132,
  "count_by_source": {"vk": 128, "tg": 4},
  "posts": [ /* по дате, от старых к новым */ ]
}
```

Поля публикации:

| Поле | Смысл |
|---|---|
| `uid` | уникальный ID в архиве: `vk-773` или `tg-587`; совпадает с адресом `post/<uid>.html` |
| `source` / `source_name` | `vk` / `tg`, «ВКонтакте» / «Telegram» |
| `original_id` | ID в источнике: номер записи стены ВК (`wall-196461758_<id>`) или номер сообщения Telegram; `null`, если у записи ВК нет точного ID |
| `vk_wall_number` | номер поста в выгрузке стены ВК (1–2184), только для ВК |
| `original_url` | ссылка на оригинал (vk.com/wall… или t.me/criticssteam/…) |
| `site_url` | страница на criticssteam.github.io |
| `title` | заголовок, как на сайте |
| `date` | ISO 8601 с часовым поясом (UTC) |
| `date_human` | дата по-русски («28 ноября 2020») |
| `text` | **полный исходный текст** без сокращений, с переносами строк и эмодзи |
| `html` | тот же текст с форматированием: только безопасные теги `b/strong/i/em/u/s/a/br/blockquote/code/pre` |
| `description` | короткое описание до 300 символов для карточек и мета-тегов (из текста ничего не выдумано) |
| `hashtags` | хэштеги поста как в оригинале, например `#Сюрреализм@CriticsSteam` |
| `rubrics` / `rubric_names` / `primary_rubric` | ключи рубрик, их названия и главная рубрика |
| `media[]` | изображения, см. ниже |
| `videos[]` | видео (VK, YouTube, Telegram), см. ниже |
| `links` | ссылки из оригинального поста (как в импорте) |
| `reposts` | вложенные репосты ВК с полным текстом, если были |
| `views` | просмотры (только Telegram, строкой, как показывал Telegram) |
| `reply_to` | для Telegram: номер поста, на который это ответ (текст того поста сюда НЕ копируется) |
| `text_corrected_from_original` | `true`, если текст был сверен с t.me и исправлен (ошибка импорта цитат) |

### Медиа

```jsonc
{
  "type": "image",
  "mime": "image/webp",
  "path": "media/img/vk/773_0.webp",        // путь внутри пакета
  "site_path": "img/vk/773_0.webp",         // путь на сайте Критиков
  "url": "https://criticssteam.github.io/img/vk/773_0.webp",
  "bytes": 123456, "sha256": "…", "width": 1280, "height": 720,
  "thumb": { "path": "media/img/vk/773_0t.webp", "url": "…", "bytes": …, "sha256": "…" },  // превью 640px, если есть
  "original_remote_url": "https://sun9-…userapi.com/…"  // исходная ссылка CDN из импорта, может устареть
}
```

Изображения хранятся в WebP: полный размер до 1600 px по длинной стороне и превью до 640 px (`…t.webp`). Порядок в `media[]` совпадает с порядком в посте. У части постов ВК картинкой служит обложка YouTube-ролика (`img/yt/<id>.webp`).

### Видео

```jsonc
{ "type": "video", "provider": "youtube" | "vk" | "telegram",
  "embed": "https://www.youtube-nocookie.com/embed/<id>?autoplay=1",   // или vk.com/video_ext.php?..., или https://t.me/criticssteam/<id>?embed=1
  "poster": "media/img/…webp",
  "telegram_widget_post": "criticssteam/587" }   // только для telegram: значение data-telegram-post
```

Сами видео не скачиваются. Их показывают через официальные плееры: iframe для YouTube и VK, скрипт `https://telegram.org/js/telegram-widget.js?22` с атрибутом `data-telegram-post` для Telegram. Так же работает и сайт Критиков: сначала показывается постер, а плеер загружается по клику.

## 5. ID и оригинальные публикации

- `vk-<N>`: пост №N из выгрузки стены ВК. Оригинал: `https://vk.com/wall-196461758_<original_id>`. Если `original_id` = `null`, ссылка ведёт на сообщество.
- `tg-<N>`: сообщение №N канала. Оригинал: `https://t.me/criticssteam/<N>`.
- `uid` стабилен: по нему строятся адреса сайта Критиков, и при обновлении архива он не меняется. На новом сайте его удобно использовать как ключ (slug), например `/story/vk-773`.

## 6. Как импортировать на другой сайт

1. Распакуйте ZIP и скопируйте `media/` в статические файлы нового сайта, сохранив пути (`media/img/vk/773_0.webp`).
2. Прочитайте `zombie-farm.json`. Каждый элемент `posts[]` превращается в страницу или запись.
3. Для текста берите `html`: это уже очищенная разметка, её можно вставлять как есть. Если нужен чистый текст, берите `text` с сохранением переносов строк (`white-space: pre-line`).
4. Картинки: `<img src="{path}" srcset="{thumb.path} 640w, {path} 1600w" width="{width}" height="{height}" loading="lazy">`.
5. Внизу каждой записи стоит ссылка на оригинал (`original_url`), а при желании и на архив Критиков (`site_url`).
6. Тексты нельзя «исправлять»: опечатки, странности и юмор авторские и сохраняются как есть.

Минимальный пример на JavaScript (Node 18+):

```js
const fs = require('fs');
const data = JSON.parse(fs.readFileSync('zombie-farm/zombie-farm.json', 'utf8'));
for (const p of data.posts) {
  const img = p.media[0] ? `<img src="${p.media[0].path}" alt="">` : '';
  fs.writeFileSync(`out/${p.uid}.html`, `<h1>${p.title}</h1><time>${p.date_human}</time>${img}<div>${p.html}</div>
<a href="${p.original_url}">Оригинал</a>`);
}
```

## 7. Как обновлять экспорт

1. Обновите архив сайта Критиков: источники данных лежат в `tools/source/` (`vk_full.json`, `tg.json`, `tg_corrections.json`), пересборка запускается командой `python3 tools/build.py` (подробности в `README.md`).
2. Запустите `python3 tools/export_zombie_farm.py --zip <файл>`.
3. Новые посты с `#Сюрреализм` попадут в экспорт автоматически. Скрипт детерминирован: на тех же данных он выдаёт тот же `zombie-farm.json`, поэтому изменения видны обычным `git diff`.

## 8. Как проверить целостность

```bash
python3 tools/export_zombie_farm.py --check        # если есть exports/zombie-farm/media — сверяет и файлы
```

Что проверяется:

- нет повторяющихся `uid`, а `count` совпадает со списком в `manifest.json`;
- у каждой публикации есть рубрика `сюрреализм` и есть текст или медиа;
- набор `uid` совпадает со списком сюрреализма в `tools/build-manifest.json`, то есть с рубрикой на сайте;
- все медиафайлы существуют, их SHA-256 совпадают с `manifest.json`.

После распаковки ZIP на другой машине файлы можно сверить и вручную, по `manifest.json → files` (размер и sha256 каждого файла).
