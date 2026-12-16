import { normalize } from "@web/core/l10n/utils";
import { patch } from "@web/core/utils/patch";
import { ProductTemplate } from "@point_of_sale/app/models/product_template";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";

// Same rule as the website and merx_product_parts: spaces, "-", "." and "/" are ignored.
const SEPARATORS = /[\s\-./]+/g;

export function codeKey(text) {
    return normalize(text || "").replace(SEPARATORS, "");
}

patch(ProductTemplate.prototype, {
    get searchString() {
        const base = super.searchString;
        const codes = normalize(this.merx_search_codes || "");
        return codes ? `${base} ${codes}` : base;
    },

    merxMatchesCode(key) {
        return (this.merx_search_codes || "")
            .split(" ")
            .some((code) => code && normalize(code).includes(key));
    },
});

patch(PosStore.prototype, {
    getProductsBySearchWord(searchWord, products) {
        // The product screen passes a one-pass iterator: read it once, then search the copy twice.
        products = Array.isArray(products) ? products : [...products];
        const matches = super.getProductsBySearchWord(searchWord, products);
        const key = codeKey(searchWord);
        if (key.length < 3) {
            return matches;
        }
        // "90919 01164" or "90919-01164" typed at the counter finds the stored code 9091901164.
        const found = new Set(matches);
        for (const product of products) {
            if (!found.has(product) && product.merxMatchesCode?.(key)) {
                matches.push(product);
            }
        }
        return matches;
    },
});

patch(ProductScreen.prototype, {
    loadProductFromDBDomain(searchProductWord) {
        // Products not loaded in the till: also look up the exact part number on the server.
        return ["|", ["merx_part_code", "=", searchProductWord], ...super.loadProductFromDBDomain(searchProductWord)];
    },
});
