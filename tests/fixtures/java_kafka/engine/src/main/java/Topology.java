class Topology {
    private static final String DEAD = "events.failed";

    void build(StreamsBuilder builder) {
        String dead = configured ? custom() : DEAD;
        KStream<String, String> source = builder.stream(
                pipeline.getSourceTopic(), options);
        source.to(dead, options);
        source.to(pipeline.getDestinationTopic(), options);
    }
}
