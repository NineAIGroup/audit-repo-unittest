package calc

// Add returns a + b.
func Add(a, b int) int { return a + b }

// Subtract returns a - b.
func Subtract(a, b int) int { return a - b }

// Discount applies 10% off at subtotal >= 100, capped at 50 off.
func Discount(subtotal float64) float64 {
	if subtotal >= 100 {
		off := subtotal * 0.10
		if off > 50 {
			off = 50
		}
		return subtotal - off
	}
	return subtotal
}

// Eligible reports whether age meets the minimum of 18.
func Eligible(age int) bool { return age >= 18 }
