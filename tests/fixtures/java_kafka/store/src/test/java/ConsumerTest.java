class ConsumerTest {
    void sends() {
        kafkaTemplate.send("test.only", "event");
    }
}
