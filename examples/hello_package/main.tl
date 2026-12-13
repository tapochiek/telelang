function greet(name) {
    send "Привет, {name}!"
}

command "/hello" {
    greet(user.name)
}
