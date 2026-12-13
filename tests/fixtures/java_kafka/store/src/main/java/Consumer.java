class Consumer {
    @KafkaListener(topicPattern = ".*", groupId = "store")
    void on(String event) {
    }
}
