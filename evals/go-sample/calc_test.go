package calc

import "testing"

func TestAdd(t *testing.T) {
	if Add(2, 3) != 5 {
		t.Fatal("Add(2,3) != 5")
	}
	if Add(-1, 1) != 0 {
		t.Fatal("Add(-1,1) != 0")
	}
}

// Deliberately weak: same-value only, cannot catch a-b -> b-a.
func TestSubtractSameValue(t *testing.T) {
	if Subtract(5, 5) != 0 {
		t.Fatal("Subtract(5,5) != 0")
	}
}

func TestDiscountThreshold(t *testing.T) {
	if Discount(100) != 90 {
		t.Fatal("Discount(100) != 90")
	}
	if Discount(99) != 99 {
		t.Fatal("Discount(99) != 99")
	}
}

func TestDiscountCap(t *testing.T) {
	if Discount(1000) != 950 {
		t.Fatal("Discount(1000) != 950 (cap 50)")
	}
}

func TestEligibleBoundary(t *testing.T) {
	if !Eligible(18) {
		t.Fatal("Eligible(18) should be true")
	}
	if Eligible(17) {
		t.Fatal("Eligible(17) should be false")
	}
}
