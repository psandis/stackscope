import org.apache.kafka.clients.producer.ProducerRecord;
class OrderSender {
    static final String ORDERS = "orders";
    void run() { producer.send(new ProducerRecord<>(ORDERS, key, value)); }
}
