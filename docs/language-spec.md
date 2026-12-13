# Спецификация TeleLang

## Массивы и списки

Списки допускают разные типы. Индекс с нуля, отрицательный отсчитывается с конца. Правая граница среза исключена. Присваивание сохраняет ссылку, срез и copy() дают поверхностную копию. append, insert, remove (первое совпадение), clear, reverse и sort меняют список на месте и возвращают null. pop возвращает удалённое значение. index ищет первое совпадение, count считает, contains проверяет наличие. Доступ за границами вызывает IndexError. Для интерполяции используются выражения TeleLang. Двойные фигурные скобки выводят литеральные скобки.

```telelang
bot "Списки"
command "/list" {
    let a = [[1], [2]]
    a[1][0] = -5
    a.append([3])
    send "{a[-1][0]} из {a.length}"
    send a[1:3]
}
```

## Словари и объекты

Ключи словаря — строки. Индекс и точка читают и записывают поля. Отсутствующий ключ вызывает KeyError, get возвращает null либо запасное значение. keys(), values() и items() создают списки в порядке вставки. has проверяет наличие, remove удаляет и возвращает значение, update объединяет, clear очищает, copy копирует верхний уровень. Вызов с круглыми скобками выбирает метод. Для ключей length, lower, upper и имён с подчёркиванием используйте индекс.

```telelang
bot "Профиль"
on message {
    let p = {name: message.text, stats: {score: 0}}
    p.stats.score += 10
    send "{p.name}: {p.stats.score}"
}
```

## Циклы for и while

for обходит списки, строки, ключи словаря или range(stop), range(start, stop[, step]). Граница stop исключена, шаг целый ненулевой. items() даёт пары. Имя итератора временно скрывает одноимённую переменную. while проверяет условие перед итерацией. В каждой итерации Python отдаёт управление asyncio. В tele test и tele ui переменная окружения TELE_TEST_LIMIT задаёт общий бюджет события (50 000 инструкций и шагов цикла).

```telelang
bot "Циклы"
command "/sum" {
    let n = 0
    for i in range(10, 0, -1) { n += i }
    while n > 50 { n -= 1 }
    send n
}
```

## Break и continue

break завершает ближайший цикл, continue начинает его следующую итерацию. Вне тела цикла оба перехода запрещены, в том числе в функции, вызванной из цикла.

```telelang
bot "Фильтр"
on message {
    for c in message.text {
        if c == " " { continue }
        if c == "." { break }
        send c
    }
}
```

## Return и возвращаемые значения функций

return завершает функцию или обработчик. Значение пишут на той же строке. Без значения результат равен null. Аргументы вычисляются слева направо, пропущенные значения по умолчанию — при каждом вызове. Параметры и локальные переменные принадлежат вызову. Передача списка или словаря сохраняет ссылку. Предел глубины вызовов — 64. Вызов импортированной функции после import "shop.tl" as shop записывается shop.price() либо shop_price().

```telelang
bot "Функции"
function greet(name, word = "Привет") { return "{word}, {name}!" }
on message { send greet(message.text) }
```

## Логические операторы

Приоритет от высокого к низкому — скобки и вызовы, свойства и индексы, унарные + и -, * / %, + -, сравнения и in, not in, contains, затем not, and, or. Двоичные операции одного уровня выполняются слева направо. and и or вычисляют правую часть только по необходимости, возвращают последний вычисленный операнд. Ложны null, false, нули, пустые строки и коллекции. Для словаря in проверяет ключи. a contains b соответствует b in a.

```telelang
bot "Проверка"
on message {
    if message.text in ["да","нет"] { send "Принято" }
    else if not message.text { send "Пусто" }
    else { send "Уточните ответ" }
}
```

## Преобразование типов

type возвращает integer, float, boolean, string, list, dict, range, null или context. number принимает конечные числа и десятичные строки со знаком, точкой или экспонентой, игнорирует крайние пробелы. int отбрасывает дробную часть к нулю. float даёт дробное число. Пустая строка, null, boolean, NaN и Infinity числами не считаются. is_number и is_integer принимают также числовые строки, is_integer требует целого представления. is_boolean, is_string, is_list, is_dict и is_null проверяют тип. bool распознаёт строки true, false, 1, 0 и пустую строку (ложь) без учёта регистра, для остальных типов действует обычная логика. list копирует итерируемое значение. string выдаёт true, false и null в нижнем регистре. Прямой send и вывод коллекций сохраняют представление Python, включая кавычки вокруг вложенных строк. У всех шести преобразований возможен второй аргумент на случай ошибки, иначе возникает ValueError.

```telelang
bot "Цена"
on message {
    let price = number(message.text, 0)
    send price * 2
}
```

## Обработка ошибок try / catch

try требует catch с именем ошибки. Необязательный finally выполняется и при выходе через return, break и continue. throw создаёт UserError. Поля ошибки — type, message, file, line. Категории включают TypeError, ValueError, IndexError, KeyError, DivisionByZeroError, NetworkError, DatabaseError и RuntimeError. Внешние ошибки получают обобщённый текст. Отмена asyncio и завершение процесса не перехватываются. Не передавайте секреты в сообщения и throw. В эмуляторе сетевые запросы без тестового ответа вызывают NetworkError.

```telelang
bot "Деление"
on message {
    try { send 10 / number(message.text) }
    catch error { send "{error.type}, строка {error.line}" }
    finally { log "Готово" }
}
```

## Работа с JSON

json.parse(text[, default]) разбирает данные, json.is_valid(text) проверяет их. json.stringify(value[, pretty]) пишет Unicode, при true форматирует с отступом в два пробела. Ошибка JsonError возникает при неверном формате, нечисловых константах, циклах и превышении лимитов — 1 МиБ UTF-8, 64 уровня, до 100 000 элементов на коллекцию. Внешний API с типом ответа application/json использует тот же разбор.

```telelang
bot "Действие"
on webapp_data {
    try { send json.parse(webapp_data).action }
    catch e { send "Ошибка данных" }
}
```
