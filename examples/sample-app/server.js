const express = require("express");

const app = express();
const stripeKey = process.env.STRIPE_API_KEY;

app.get("/health", (request, response) => response.json({ payments: Boolean(stripeKey) }));
app.listen(5123);
