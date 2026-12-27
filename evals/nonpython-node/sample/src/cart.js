"use strict";
// Tiny non-Python sample app for the A3a proof (NIN-886).
// Behaviours (inventory):
//  B1 subtotal sums price*qty
//  B2 SAVE10 code gives 10% off, case-insensitive
//  B3 unknown code gives no discount
//  B4 free shipping at subtotal >= 100, otherwise fee 5
//  B5 empty cart shipping is 0
//  B6 tax is 8% of the discounted subtotal, rounded to cents

function subtotal(items) {
  return items.reduce((sum, item) => sum + item.price * item.qty, 0);
}

function discountRate(code) {
  if (!code) return 0;
  if (code.toUpperCase() === "SAVE10") return 0.1;
  return 0;
}

function shippingFee(amount) {
  if (amount === 0) return 0;
  if (amount >= 100) return 0;
  return 5;
}

function tax(amount) {
  return Math.round(amount * 0.08 * 100) / 100;
}

function total(items, code) {
  const sub = subtotal(items);
  const discounted = sub * (1 - discountRate(code));
  return discounted + shippingFee(discounted) + tax(discounted);
}

module.exports = { subtotal, discountRate, shippingFee, tax, total };
