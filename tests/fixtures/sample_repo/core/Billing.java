package core;

/** Computes invoice totals. */
public class Billing {
    private final double taxRate;

    public Billing(double taxRate) {
        this.taxRate = taxRate;
    }

    /** Applies tax to a subtotal. */
    public double totalWithTax(double subtotal) {
        return round(subtotal * (1 + taxRate));
    }

    private double round(double value) {
        return Math.round(value * 100.0) / 100.0;
    }
}
