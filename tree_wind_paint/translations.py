# SPDX-License-Identifier: GPL-3.0-or-later
"""
Russian translations of the add-on's labels, tooltips and reports.

Blender shows them when Preferences > Interface > Language is Russian and
Translation of Tooltips / Interface is enabled. Strings Blender itself
already translates ("Materials", "Channel", "From", "To", "Apply") are not
repeated here. Formatted labels and reports go through iface_().

Contexts: "*" is the default (property names, tooltips, labels), "Operator"
is used for operator labels (bl_label).
"""

import bpy

_OP = "Operator"


def iface_(text):
    return bpy.app.translations.pgettext_iface(text)


ru_RU = {
    ("*", "Adapt to Height"): "Адаптировать к высоте",
    ("*", "Reference Height"): "Эталонная высота",
    ("*", "Reduce branch and leaf movement on shorter plants"):
        "Уменьшать размах движения ветвей и листьев у невысоких растений",
    ("*", "Trees at this height or taller use the full branch and leaf amplitudes"):
        "При этой высоте и выше ветви и листья движутся с полной амплитудой",
    ("*", "Cycles cancelled the AO bake"): "Cycles отменил запекание AO",
    # --- panels -------------------------------------------------------------
    ("*", "Tree Wind"): "Ветер дерева",
    ("*", "Tree Structure"): "Структура дерева",
    ("*", "Tree"): "Дерево",
    ("*", "Reeds"): "Тростник",
    ("*", "Choose the Auto Paint mode for this scene"): "Выберите режим автопокраски для этой сцены",
    ("*", "Trees, shrubs and grass cards"): "Деревья, кусты и карточки травы",
    ("*", "Separate upright stems with leaves and seed heads. "
          "Bend increases along local Z from the object origin to the tallest stem tip"):
        "Отдельные стебли с листьями и початками. Изгиб нарастает вдоль локальной оси Z "
        "от точки привязки объекта до верхушки самого высокого стебля",
    ("*", "B starts at the object origin"): "B от точки привязки объекта",
    (_OP, "Show Stems"): "Показать стебли",
    ("*", "No upright stems found. Use Auto for mixed materials or Bark for stems"):
        "Стебли не найдены. Задайте «Авто» для общего материала или «Кора» для стеблей",
    ("*", "Painted {:s} on {:d} stems"): "Окрашены каналы {:s}. Стеблей — {:d}",
    (_OP, "Reset Settings"): "Сбросить настройки",
    ("*", "Restore the Auto Paint and Tree Structure defaults for this scene. "
          "Use Auto Paint to apply them to a mesh"):
        "Вернуть настройки автопокраски и структуры дерева по умолчанию для этой сцены. "
        "Чтобы применить их к мешу, запустите автопокраску",
    ("*", "Manual Paint by Channel"): "Ручное рисование по каналам",
    ("*", "Paint by UV"): "Красить по UV",
    ("*", "Select a tree mesh"): "Выберите меш дерева",
    ("*", "No materials: roles are guessed by shape"): "Нет материалов: роли угадываются по форме",
    ("*", "How to Use"): "Как пользоваться",
    ("*", "1. Edit Mode: select the leaves"): "1. Edit Mode: выдели листья",
    ("*", "   (the UV editor shows them)"): "   (их UV видны в редакторе)",
    ("*", "2. Pick the channel and values"): "2. Выбери канал и значения",
    (_OP, "Swap Values"): "Поменять значения",
    (_OP, "Randomize Parts"): "Рандом частей",
    ("*", "Give every loose part of the mesh its own random value between the brush "
          "value and the second value (only the selected parts with selection masking)"):
        "Каждой отдельной части меша — своё случайное значение между значением кисти и вторым "
        "значением (при маске выделения — только выделенным частям)",
    ("*", "Random values on {:d} parts"): "Случайные значения на {:d} частях",
    (_OP, "Levels"): "Уровни",
    ("*", "Levels of the channel being painted: input black and white points, gamma, "
          "output range (only the selection with selection masking)"):
        "Уровни канала, который красится: входные чёрная и белая точки, гамма, выходной "
        "диапазон (при маске выделения — только выделенное)",
    ("*", "Input Black"): "Вход: чёрная точка",
    ("*", "This value and lower become the output black"):
        "Это значение и ниже становятся выходным чёрным",
    ("*", "Input White"): "Вход: белая точка",
    ("*", "This value and higher become the output white"):
        "Это значение и выше становятся выходным белым",
    ("*", "Midtones: above 1 brighter, below 1 darker"): "Средние тона: больше 1 — светлее, меньше 1 — темнее",
    ("*", "Output Black"): "Выход: чёрный",
    ("*", "Value the input black becomes"): "Во что превращается входная чёрная точка",
    ("*", "Output White"): "Выход: белый",
    ("*", "Value the input white becomes"): "Во что превращается входная белая точка",
    ("*", "Input"): "Вход",
    ("*", "Output"): "Выход",
    (_OP, "Fill"): "Залить",
    ("*", "Fill the faces shown in the UV editor with the brush value, in the picked "
          "channel and blend (Ctrl+X)"):
        "Залить грани, видимые в UV-редакторе, значением кисти в выбранный канал и с выбранным "
        "наложением (Ctrl+X)",
    ("*", "Filled {:d} faces"): "Залито граней: {:d}",
    ("*", "Swap the brush value and the second value (X in Vertex Paint)"):
        "Поменять местами значение кисти и второе значение (X в Vertex Paint)",
    ("*", "Drag across a card in the UV editor: the channel goes from the brush value "
          "at the start to the second value at the end, on every copy of that card"):
        "Протяните через карточку в UV-редакторе: канал идёт от значения кисти в начале "
        "ко второму значению в конце, на всех копиях этой карточки",
    ("*", "Along the line"): "Вдоль линии",
    ("*", "Out from the start point, inside a circle"): "От начальной точки, внутри круга",
    ("*", "Start Value"): "Значение в начале",
    ("*", "End Value"): "Значение в конце",
    ("*", "Drag across a card: {:s} goes {:.2f} → {:.2f}. Esc / right click cancels"):
        "Протяните через карточку: {:s} от {:.2f} до {:.2f}. Esc / правый клик — отмена",
    ("*", "Start"): "Начало",
    ("*", "End"): "Конец",
    ("*", "3. Linear or Radial, then drag"): "3. «Линейный» или «Радиальный»,",
    ("*", "   across a card: stem to tip"): "   протяни: черенок → кончик",
    ("*", "Card Under Cursor: that card"): "«Карточка под курсором»: эта",
    ("*", "   and every copy of it"): "   карточка и все её копии",
    ("*", "All Faces: all selected faces"): "«Все грани»: все выделенные",
    ("*", "   at once (select a group)"): "   сразу (выдели группу)",
    ("*", "Esc / right click: cancel"): "Esc / правый клик — отмена",
    ("*", "1. Paint one copy"): "1. Покрась одну копию",
    ("*", "   (Manual Paint by Channel)"): "   («Ручное рисование»)",
    ("*", "2. Select it: Edit Mode, or"): "2. Выдели её: Edit Mode",
    ("*", "   Vertex Paint with face mask"): "   или Vertex Paint с маской граней",
    ("*", "3. Copy to Same UV: every"): "3. «Копировать на те же UV»:",
    ("*", "   face at the same UV points"): "   все грани в тех же UV-точках",
    ("*", "   gets its values"): "   получат её значения",
    ("*", "UV Gradient: UV Editor >"): "UV-градиент: UV-редактор >",
    ("*", "   Sidebar > Tree Wind"): "   боковая панель > Ветер дерева",
    ("*", "Attribute: "): "Атрибут: ",
    ("*", "WindColor (new)"): "WindColor (будет создан)",
    ("*", "Painting {:s} of {:s}"): "Красится {:s} из {:s}",

    # --- material roles -----------------------------------------------------
    ("*", "Wind Role"): "Роль для ветра",
    ("*", "What these faces are for wind painting"): "Чем считать эти грани при покраске под ветер",
    ("*", "Auto"): "Авто",
    ("*", "By the name (leaf, needle... are leaves; dead, dry... are bare "
          "branches; bark, trunk, branch... are bark), otherwise by shape: small "
          "loose islands are leaves"):
        "По имени (leaf, needle, лист... — листья; dead, dry, сух... — голые ветки; bark, "
        "trunk, branch, кора... — кора), иначе по форме: мелкие отдельные острова — листья",
    ("*", "Bark"): "Кора",
    ("*", "Bare Branches"): "Голые ветки",
    ("*", "by shape"): "по форме",
    ("*", "Alpha: ambient occlusion"): "Альфа: затенение (AO)",
    ("*", "Write the alpha channel: ambient occlusion baked with Cycles, darker toward "
          "the ground (the Crysis convention: A = AO)"):
        "Записывать альфа-канал: затенение (AO), запечённое в Cycles, темнее к земле "
        "(как в Crysis: A = AO)",
    ("*", "AO Range"): "Дистанция AO",
    ("*", "How far occluders count, as a share of tree height"):
        "На каком расстоянии учитываются затеняющие части, доля высоты дерева",
    ("*", "Ground Gradient"): "Градиент от земли",
    ("*", "Ground fade as a fraction of plant height. In Reeds, a leaf that dips below the object "
          "origin has no flutter, even at zero fade. AO follows actual height and halves at the origin"):
        "Высота градиента в долях высоты растения. Если часть листа тростника ниже пивота, R равен нулю "
        "на всём листе даже при отключённом градиенте. AO зависит от высоты и у пивота уменьшается вдвое",
    ("*", "AO bake failed: {:s}"): "Не удалось запечь AO: {:s}",
    ("*", "Preview: turn on RGB for export"): "Превью: для экспорта включи RGB",
    ("*", "Channel view: Object Mode only"): "Показ каналов: только Object Mode",
    (_OP, "Gradient"): "Градиент",
    ("*", "Drag in the viewport: the channel goes from the brush value at the start "
          "to the second value at the end"):
        "Протяните во вьюпорте: канал идёт от значения кисти в начале ко второму значению в конце",
    ("*", "Along a line, inside a cylinder around it"): "Вдоль линии, внутри цилиндра вокруг неё",
    ("*", "Out from a point, inside a circle or a sphere"): "От точки, внутри круга или сферы",
    ("*", "Linear"): "Линейный",
    ("*", "Radial"): "Радиальный",
    (_OP, "Linear"): "Линейный",
    (_OP, "Radial"): "Радиальный",
    ("*", "Blend"): "Наложение",
    ("*", "Replace"): "Замена",
    ("*", "The new value replaces the old one"): "Новое значение заменяет старое",
    ("*", "Add"): "Добавить",
    ("*", "The new value is added to the old one"): "Новое значение прибавляется к старому",
    ("*", "Multiply"): "Умножить",
    ("*", "The old value is multiplied by the new one"): "Старое значение умножается на новое",
    ("*", "How the brush and the gradients combine with the channel "
          "(the same as the brush blend in the header)"):
        "Как кисть и градиенты накладываются на канал (то же, что режим смешивания кисти в шапке)",
    ("*", "Shape"): "Форма",
    ("*", "Circle"): "Круг",
    ("*", "A circle on the screen: everything inside it as seen"):
        "Круг на экране: всё, что видно внутри него",
    ("*", "Sphere"): "Сфера",
    ("*", "A sphere in 3D around the point on the surface where the drag starts"):
        "Сфера в 3D вокруг точки на поверхности, где начат жест",
    ("*", "Cylinder Radius"): "Радиус цилиндра",
    ("*", "Radius of the cylinder the linear gradient paints in (mouse wheel while dragging)"):
        "Радиус цилиндра, внутри которого красит линейный градиент (колесо мыши во время жеста)",
    ("*", "Run it from the 3D viewport"): "Запускайте из 3D-вьюпорта",
    ("*", "Drag a line · wheel while dragging: cylinder radius · Esc / right click: cancel"):
        "Протяните линию · колесо во время жеста: радиус цилиндра · Esc / правый клик: отмена",
    ("*", "Drag from the centre · Esc / right click: cancel"):
        "Протяните от центра · Esc / правый клик: отмена",
    ("*", "Gradient on {:d} vertices"): "Градиент на {:d} вершинах",
    ("*", "Sidebar Tab"): "Вкладка боковой панели",
    ("*", "Tab of the 3D View and UV editor sidebars the panels sit in"):
        "Вкладка боковых панелей 3D-вида и UV-редактора, где стоят панели аддона",
    ("*", "Hotkeys: UV Editor"): "Горячие клавиши: UV-редактор",
    ("*", "Hotkeys are not available in this session"): "Горячие клавиши в этом сеансе недоступны",
    ("*", "In Vertex Paint, X and Ctrl+X are Blender's own keys"):
        "В Vertex Paint X и Ctrl+X — собственные клавиши Blender",
    ("*", "Notes"): "Заметки",
    ("*", "The wind preview moves the tree only while the timeline plays"):
        "Предпросмотр ветра двигает дерево, только пока играет таймлайн",
    ("*", "Unpin and stop wind before exporting a static tree"):
        "Перед экспортом дерева без анимации открепи модификатор и останови ветер",
    (_OP, "Pin Wind Modifier"): "Закрепить модификатор ветра",
    ("*", "Keep the Geometry Nodes modifier for keyframes and rendering. "
          "Unpin to remove it on stop or immediately if paused. Slider values are kept"):
        "Оставить модификатор Geometry Nodes для ключевых кадров и рендера. "
        "Если открепить его, он удалится при остановке или сразу, если ветер уже остановлен. "
        "Значения параметров сохранятся",
    ("*", "Wind Preview"): "Предпросмотр ветра",
    (_OP, "Wind Preview"): "Предпросмотр ветра",
    (_OP, "Reset Wind Parameters"): "Сбросить параметры ветра",
    ("*", "Restore the stem, branch, leaf and wind vector defaults for this tree"):
        "Вернуть параметры движения ствола, ветвей, листьев и вектор ветра "
        "по умолчанию для выбранного дерева",
    ("*", "Start or stop wind for the active tree. Other trees keep playing. "
          "New UNIGINE Animation measures the height unless you set it manually"):
        "Запустить или остановить ветер для активного дерева. Остальные деревья продолжат "
        "двигаться. New UNIGINE Animation измеряет высоту, если она не задана вручную",
    ("*", "Choose the wind formula for this object. Each model keeps its own settings"):
        "Выбрать формулу ветра для этого объекта. У каждого режима свои настройки",
    (_OP, "Wind Model"): "Модель ветра",
    (_OP, "Auto"): "Авто",
    (_OP, "Auto Height"): "Определить высоту дерева",
    ("*", "Set Object Height once from the tree at rest along its local Z axis, "
          "including object scale. Click again after resizing"):
        "Измерить высоту дерева в покое по локальной оси Z с учётом масштаба. "
        "После изменения размера нажми ещё раз",
    ("*", "Tree height is outside the Object Height range"):
        "Высота дерева выходит за пределы диапазона Object Height",
    ("*", "The tree moves only while playing"): "Дерево движется только при воспроизведении",
    (_OP, "Play Wind"): "Играть ветер",
    (_OP, "Stop"): "Стоп",
    ("*", "Stop"): "Стоп",
    (_OP, "Remove Wind Preview"): "Убрать предпросмотр ветра",
    ("*", "Take the wind preview modifier off this tree (its values are kept)"):
        "Снять модификатор предпросмотра ветра с дерева (значения сохраняются)",
    ("*", "No short repeat at these speeds"): "При этих скоростях короткого повтора нет",
    ("*", "Repeats every {:.2f} s ({:d} frames)"): "Повтор каждые {:.2f} с ({:d} кадров)",
    (_OP, "Loop Frame Range"): "Диапазон кадров на повтор",
    ("*", "Set the scene's frame range to one full repeat of the wind, so playback and renders "
          "loop"):
        "Выставить диапазон кадров сцены ровно на один повтор ветра, чтобы воспроизведение и "
        "рендер зацикливались",
    ("*", "Frames {:d}-{:d}: the wind repeats every {:.2f} s"):
        "Кадры {:d}–{:d}: ветер повторяется каждые {:.2f} с",
    ("*", "Pinned for rendering"): "Закреплено для рендера",
    ("*", "Stop before static export"): "Останови ветер перед экспортом",
    ("*", "Invert"): "Инвертировать",
    ("*", "Turn the result over: black becomes white (after the levels)"):
        "Перевернуть результат: чёрное станет белым (после уровней)",
    ("*", "Leaf AO"): "AO листьев",
    ("*", "What the leaves get in the alpha channel"): "Что листья получают в альфа-канал",
    ("*", "Baked AO"): "Запечённый AO",
    ("*", "Crown Depth"): "Глубина кроны",
    ("*", "Darken leaves by their distance inside the foliage envelope"):
        "Чем глубже лист под внешней поверхностью кроны, тем он темнее",
    ("*", "Crown Center"): "К центру кроны",
    ("*", "Crown Pivot Offset"): "Смещение пивота кроны",
    ("*", "Move this object's AO pivot from the automatic foliage center along its local axes. "
          "Use Auto Paint to apply the shading"):
        "Сдвигает пивот AO от автоматического центра листвы по локальным осям объекта. "
        "Чтобы применить затенение, запустите автопокраску",
    ("*", "Darken leaves toward the center of the foliage bounds"):
        "Затемнять листья к центру кроны с учётом её ширины и высоты",
    ("*", "Leaf AO Black Point"): "Точка чёрного AO листьев",
    ("*", "Lift black to this value and keep white at 1. In Reeds, Ground Gradient applies afterwards"):
        "Чёрный осветляется до этого значения, белый остаётся белым. У тростника градиент от земли применяется после этого",
    ("*", "The baked ambient occlusion, as on the bark"): "Запечённое затенение, как на коре",
    ("*", "Alpha 1: no shading on leaves"): "Альфа 1: без затенения листьев",
    ("*", "From Red"): "Из красного",
    ("*", "The leaf's red channel (flutter: 0 at the stem, 1 at the tip), so the leaf is darker "
          "toward the branch"):
        "Красный канал листа (трепет: 0 у черешка, 1 на кончике), так что лист темнее к ветке",
    (_OP, "Pick Channel"): "Выбрать канал",
    ("*", "Show and paint only this channel. Shift: add it to the channels already on (or take "
          "it off)"):
        "Показывать и красить только этот канал. Shift: добавить к уже включённым (или убрать)",
    ("*", "All channels: R G B A"): "Все каналы: R G B A",
    (_OP, "All"): "Все",
    (_OP, "UV Brush"): "UV-кисть",
    (_OP, "Brush"): "Кисть",
    ("*", "UV Brush"): "UV-кисть",
    ("*", "Paint the channel with the mouse in the UV editor: every copy of the card under the "
          "brush is painted too. [ ] resize, Esc or right click: done"):
        "Красить канал мышью в UV-редакторе: все копии карточки под кистью красятся тоже. "
        "[ ] — размер, Esc или правый клик — готово",
    ("*", "Brush Radius"): "Радиус кисти",
    ("*", "Radius of the UV brush on the screen ([ and ] while painting)"):
        "Радиус UV-кисти на экране ([ и ] во время рисования)",
    ("*", "Hardness"): "Жёсткость",
    ("*", "Share of the brush radius painted at full strength; it fades out beyond"):
        "Доля радиуса кисти с полной силой; дальше к краю ослабевает",
    ("*", "Color Preview"): "Превью цвета",
    ("*", "Show in the UV editor the faces the UV tools paint, filled with the picked channel as "
          "a grey. Copies of a card that lie on top of each other are drawn once"):
        "Показать в UV-редакторе грани, которые красят UV-инструменты, залитые выбранным каналом "
        "в сером. Копии карточки, лежащие друг на друге, рисуются один раз",
    ("*", "Opacity of the color preview: lower it to see the texture through"):
        "Непрозрачность превью цвета: уменьши, чтобы видеть текстуру сквозь него",
    ("*", "UV Brush: drag to paint · [ ] size · Esc / right click: done"):
        "UV-кисть: тяни, чтобы красить · [ ] — размер · Esc / правый клик — готово",
    ("*", "The edit mesh does not match the mesh: leave Edit Mode and back"):
        "Меш в режиме редактирования не совпадает с мешем: выйди из Edit Mode и вернись",
    ("*", "Wind"): "Ветер",
    ("*", "The AO bake uses Cycles; other objects are hidden while it bakes"):
        "AO запекается через Cycles; остальные объекты на это время скрываются",
    ("*", "TWP_* colour attributes are helpers: turn on R G B (or Show Wind Colors) before export"):
        "Атрибуты TWP_* — вспомогательные: перед экспортом включи R G B (или «Показать цвета ветра»)",
    ("*", "AO on Leaves"): "AO на листьях",
    ("*", "Write the shading into leaves too; off: leaves get alpha 1 (no shading)"):
        "Записывать затенение и в листья; выключено — у листьев альфа 1 (без затенения)",
    ("*", "Brush Value"): "Значение кисти",
    ("*", "Value the brush paints into the channel (X swaps it with the second value)"):
        "Значение, которое кисть пишет в канал (X меняет его со вторым)",
    ("*", "Second Value"): "Второе значение",
    ("*", "The second brush value (X swaps the two)"): "Второе значение кисти (X меняет их местами)",
    ("*", "Alt+LMB:"): "Alt+ЛКМ:",
    ("*", "X: swap"): "X: обмен",
    ("*", "Ctrl+X: fill"): "Ctrl+X: залить",
    (_OP, "Sample Channel Value"): "Взять значение канала",
    ("*", "Use the channel value under the cursor as the brush value"):
        "Взять значение канала под курсором для кисти",
    (_OP, "Cancel"): "Отмена",
    ("*", "Dead or leafless branches: no leaf hangs on them and they do not bend"):
        "Сухие ветки и ветки без листьев: листья на них не вешаются, и они не гнутся",
    ("*", "Trunk and branches"): "Ствол и ветки",
    ("*", "Leaves"): "Листья",
    ("*", "Leaf cards"): "Карточки листьев",
    ("*", "Skip"): "Пропустить",
    ("*", "Leave these faces unpainted"): "Не красить эти грани",

    # --- auto paint settings ------------------------------------------------
    ("*", "Write and show the red channel (leaf flutter)"): "Записывать и показывать красный канал (дрожание листьев)",
    ("*", "Write and show the green channel (time offset)"): "Записывать и показывать зелёный канал (сдвиг по времени)",
    ("*", "Write and show the blue channel (branch bend)"): "Записывать и показывать синий канал (изгиб веток)",
    ("*", "Bend Curve"): "Кривая изгиба",
    ("*", "Steepness of the blue gradient: 1 is linear, higher keeps the bend near the tips"):
        "Крутизна синего градиента: 1 — линейно, больше — изгиб сосредоточен у кончиков",
    ("*", "Leafless Branches Don't Bend"): "Голые ветки не гнутся",
    ("*", "Branches with no leaves on them or on anything they carry get no blue "
          "gradient: they keep the blue of the point they grow from (0 on the trunk)"):
        "Ветки без листьев (ни на них, ни на том, что на них растёт) не получают синего "
        "градиента: у них синий точки, откуда они растут (на стволе — 0)",
    ("*", "Phase Seed"): "Сид фазы",
    ("*", "Phase Link Distance"): "Дистанция связи для фазы",
    ("*", "Shown only when faces use Leaves and none use Bark or Bare Branches. "
          "On trees, leaves inherit G from their branch.\n"
          "On foliage-only meshes, vertices within this distance share G (local Blender units). "
          "Zero links only coincident vertices"):
        "Поле видно только при наличии граней с ролью «Листья» и отсутствии граней с ролью "
        "«Кора» или «Голые ветки». На дереве листья наследуют фазу G своей ветви.\n"
        "У листвы без коры вершины в пределах указанного расстояния получают общую фазу G. "
        "Расстояние задано в локальных единицах Blender. При нуле вершины должны точно совпадать",
    ("*", "Shuffles the green values"): "Перемешивает значения зелёного",
    ("*", "Flutter Curve"): "Кривая дрожания",
    ("*", "Card Link Distance"): "Дистанция связи карточек",
    ("*", "Maximum gap from a card base to another card's edge in local mesh units. "
          "Zero keeps direct contacts only. Linked cards inherit RGB at the joint.\n"
          "Requires foliage and wood. Run Auto Paint to update"):
        "Максимальный зазор от основания карточки до ребра другой карточки в локальных единицах меша. "
        "При нуле учитываются только касания. В точке соединения карточка наследует RGB.\n"
        "Работает на мешах с листвой и древесиной. Для пересчёта нажмите «Автопокраска»",
    ("*", "Steepness of the red gradient from the leaf stem to its tip"):
        "Крутизна красного градиента от черенка листа к кончику",
    ("*", "Fork Ratio"): "Порог развилки",
    ("*", "The trunk ends at the first branch at least this long compared to "
          "the rest of the trunk. Set to 0 to keep the trunk through the fork"):
        "Ствол заканчивается на первой ветке, длина которой не меньше этой доли от "
        "оставшегося ствола. При 0 ствол продолжается за развилкой",
    ("*", "Fork Max Angle"): "Макс. угол развилки",
    ("*", "Only a branch growing upward within this angle of vertical can split "
          "the trunk; a long branch going sideways (pines, firs) is just a branch"):
        "Разделить ствол может только ветка, растущая вверх не дальше этого угла от вертикали; "
        "длинная ветка вбок (сосна, ель) — просто ветка",
    ("*", "Min Branch"): "Мин. ветка",
    ("*", "Shorter tips (share of tree height) are bark bumps, not branches"):
        "Более короткие отростки (доля высоты дерева) — неровности коры, а не ветки",
    ("*", "Copy the red channel"): "Копировать красный канал",
    ("*", "Copy the green channel"): "Копировать зелёный канал",
    ("*", "Copy the blue channel"): "Копировать синий канал",
    ("*", "Copy the alpha channel"): "Копировать альфа-канал",
    ("*", "Ambient occlusion"): "Затенение (AO)",
    ("*", "Ambient occlusion: every copy of a card gets the same value"):
        "Затенение (AO): все копии карточки получают одно значение",
    ("*", "Leaf flutter"): "Дрожание листьев",
    ("*", "Branch bend"): "Изгиб веток",
    ("*", "Curve"): "Кривая",
    ("*", "1 is linear, higher keeps the gradient low until near its end"):
        "1 — линейно, больше — градиент остаётся низким почти до конца",
    ("*", "Scope"): "Область",
    ("*", "Card Under Cursor"): "Карточка под курсором",
    ("*", "Only the UV island the drag starts on, on every leaf that shares its UVs"):
        "Только UV-остров, с которого начат жест, на всех листьях с теми же UV",
    ("*", "All Faces"): "Все грани",
    ("*", "Every face shown in the UV editor"): "Все грани, видимые в UV-редакторе",

    # --- operators ----------------------------------------------------------
    (_OP, "Auto Paint"): "Автопокраска",
    ("*", "Auto Paint {:s}"): "Автопокраска {:s}",
    ("*", "Paint wind colours from the tree's structure: B bends branches toward "
          "their tips, G gives each big branch its own time offset, R makes leaf "
          "tips flutter"):
        "Покрасить цвета ветра по структуре дерева: B изгибает ветки к кончикам, "
        "G даёт каждой крупной ветке свой сдвиг по времени, R заставляет кончики листьев дрожать",
    (_OP, "Show Branches"): "Показать ветки",
    ("*", "Paint each found branch and the leaves hanging on it in its own colour "
          "into a separate attribute, to check how the tree was understood"):
        "Покрасить каждую найденную ветку и её листья своим цветом в отдельный атрибут, "
        "чтобы проверить, как распознано дерево",
    (_OP, "Paint Channel"): "Красить канал",
    ("*", "Paint this channel alone as greyscale in Vertex Paint; "
          "Apply writes it back without touching the other channels"):
        "Красить только этот канал в оттенках серого в Vertex Paint; "
        "«Применить канал» запишет его обратно, не трогая другие каналы",
    (_OP, "Apply Channel"): "Применить канал",
    ("*", "Write the painted grey back into its channel and remove the temporary attribute"):
        "Записать покрашенный серый обратно в канал и удалить временный атрибут",
    ("*", "Drop the painted grey; the channel keeps its old values"):
        "Отбросить покрашенный серый; канал сохранит старые значения",
    (_OP, "Show Wind Colors"): "Показать цвета ветра",
    ("*", "Show the wind colours themselves in the viewport and remove the helper "
          "attributes of Show Branches and of the channel view, ready for export"):
        "Показать во вьюпорте сами цвета ветра и удалить вспомогательные атрибуты "
        "«Показать ветки» и показа каналов — готово к экспорту",
    ("*", "Cycles is turned off in Preferences > Add-ons"):
        "Cycles выключен в Настройки > Дополнения",
    (_OP, "Copy to Same UV"): "Копировать на те же UV",
    ("*", "Copy the colour of the selected faces to every face of the same material "
          "whose corners sit at the same UV points, i.e. to all copies of the same "
          "piece (a leaf card, a twig...). Select the painted copy in Edit Mode or "
          "with face selection masking"):
        "Скопировать цвет выделенных граней на все грани того же материала, углы которых "
        "лежат в тех же UV-точках, то есть на все копии того же куска (карточки листа, "
        "веточки...). Выделите покрашенную копию в Edit Mode или маской выделения граней",
    (_OP, "UV Gradient"): "UV-градиент",
    ("*", "Red: leaf flutter"): "Красный: дрожание листьев",
    ("*", "Green: time offset"): "Зелёный: сдвиг по времени",
    ("*", "Blue: branch bend"): "Синий: изгиб веток",

    # --- reports ------------------------------------------------------------
    ("*", "No channels selected"): "Не выбран ни один канал",
    ("*", "Apply or cancel the channel being painted first"):
        "Сначала примените или отмените покраску канала",
    ("*", "Painted {:s}: {:d} branches ({:d} limbs), {:d} leaves, {:.2f} s"):
        "Покрашено {:s}: веток {:d} (сучьев {:d}), листьев {:d}, {:.2f} с",
    ("*", "{:d} branches ({:d} limbs, {:d} levels), {:d} leaves; shown in attribute TWP_Branches"):
        "Веток {:d} (сучьев {:d}, уровней {:d}), листьев {:d}; показано в атрибуте TWP_Branches",
    ("*", "No paintable faces: assign a Leaves or Bark material role"):
        "Нет граней для покраски. Назначьте материалу роль «Листья» или «Кора»",
    ("*", "{:d} foliage islands in {:d} phase groups"):
        "Островков листвы: {:d}, групп фазы: {:d}",
    ("*", "Attribute \"{:s}\" is gone: give the wind colours that name again, or Cancel"):
        "Атрибут «{:s}» пропал: верни цветам ветра это имя или нажми «Отмена»",
    ("*", "No wind colours yet: run Auto Paint"): "Цветов ветра ещё нет: запустите автопокраску",
    ("*", "Select the painted leaf: Edit Mode, or Vertex Paint with face selection masking"):
        "Выделите покрашенный лист: Edit Mode или Vertex Paint с маской выделения граней",
    ("*", "The mesh has no UV map"): "У меша нет UV-карты",
    ("*", "Nothing selected: select the painted leaf"): "Ничего не выделено: выделите покрашенный лист",
    ("*", "No other faces share these UV points"): "Других граней в этих UV-точках нет",
    ("*", "Copied {:s} to {:d} faces"): "{:s} скопировано на {:d} граней",
    ("*", "No faces in the UV editor: select leaves in Edit Mode"):
        "В UV-редакторе нет граней: выделите листья в Edit Mode",
    ("*", "Run it from the UV editor"): "Запускайте из UV-редактора",
    ("*", "Drag a line, not a click"): "Нужно протянуть линию, а не кликнуть",
    ("*", "Gradient on {:d} faces"): "Градиент на {:d} гранях",
}

translations_dict = {"ru_RU": ru_RU}


def register():
    bpy.app.translations.register(__package__, translations_dict)


def unregister():
    bpy.app.translations.unregister(__package__)
