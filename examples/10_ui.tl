bot "StudioBot"

command "/start" {
    log "Начало диалога"
    send "Привет, {user.name}! Открыть профиль?"
    buttons { "Мой профиль" -> profile() }
}

function profile() {
    send "Ваш ID: {user.id}"
}

command "/shop" {
    send "Откройте магазин"
    buttons { "Магазин" -> webapp("https://example.org/shop") }
}

command "/pin" { pin reply }
command "/clean" { delete message }
command "/mute" { mute user for 30 minutes }

on webapp_data { send "Mini App: {webapp_data}" }
on message { send "Эхо: {message.text}" }
