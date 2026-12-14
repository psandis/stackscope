package main
var addr = os.Getenv("CART_ADDR")
var conn = grpc.Dial(addr)
