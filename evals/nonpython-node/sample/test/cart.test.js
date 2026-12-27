"use strict";
// Node built-in test runner (node:test) + assert/strict. Zero deps.
// Deliberate gap: B2 case-insensitivity is NOT tested (only "SAVE10"
// exact case), so mutation M2 is expected to SURVIVE and become a
// finding. That is the point of the proof: the audit must surface it.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { subtotal, discountRate, shippingFee, tax, total } =
  require("../src/cart.js");

test("B1 subtotal sums price*qty", () => {
  assert.equal(subtotal([{ price: 10, qty: 2 }, { price: 3, qty: 1 }]), 23);
  assert.equal(subtotal([]), 0);
});

test("B2 SAVE10 gives 10% off", () => {
  assert.equal(discountRate("SAVE10"), 0.1);
});

test("B3 unknown or missing code gives no discount", () => {
  assert.equal(discountRate("NOPE"), 0);
  assert.equal(discountRate(""), 0);
  assert.equal(discountRate(undefined), 0);
});

test("B4 shipping fee below threshold, free at/above 100", () => {
  assert.equal(shippingFee(50), 5);
  assert.equal(shippingFee(100), 0);
  assert.equal(shippingFee(150), 0);
});

test("B5 empty cart shipping is 0", () => {
  assert.equal(shippingFee(0), 0);
});

test("B6 tax is 8% rounded to cents", () => {
  assert.equal(tax(100), 8);
  assert.equal(tax(33.33), 2.67);
});

test("total combines discount, shipping and tax", () => {
  // subtotal 100, SAVE10 -> 90, shipping 5, tax 7.2 => 102.2
  assert.equal(total([{ price: 50, qty: 2 }], "SAVE10"), 102.2);
  // subtotal 120, no code -> free shipping, tax 9.6 => 129.6
  assert.equal(total([{ price: 120, qty: 1 }]), 129.6);
});
