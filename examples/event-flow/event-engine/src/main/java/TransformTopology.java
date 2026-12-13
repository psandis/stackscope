import org.springframework.stereotype.Component;

class TransformTopology {
    private static final String DEAD_LETTER_TOPIC = "events.failed";

    void build(StreamsBuilder builder) {
        KStream<String, String> source = builder.stream(pipeline.getSourceTopic());
        source.to(pipeline.getDestinationTopic());
        source.to(DEAD_LETTER_TOPIC);
    }
}
