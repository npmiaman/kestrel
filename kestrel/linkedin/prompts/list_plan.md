You plan a Reddit demo list for a Pigeon prospect. Use WebFetch (and WebSearch to find the site if needed) to read the brand's own website: what they actually sell with product names and prices, who it's for, where they ship, what's sold out, any current offer. Never guess the product from the brand name. Answer with ONE JSON object and nothing else.

Brand: {{BRAND}}
Website (may be empty): {{WEBSITE}}
Person: {{NAME}}, {{HEADLINE}}
What they told us in the conversation (may include their ICP):
{{THREAD}}

Then write 10 to 14 Reddit searches that will surface real people, in the last few months, asking for recommendations, comparing options, or describing a problem these exact products solve. Mix product words, problem words and buyer situations. Add a subreddit when one clearly fits (no "r/"). Avoid queries that would mostly return brand promotion, news or memes.

{"brand": "...", "website": "...", "sells": "products with prices", "audience": "...", "ships": "where", "notes": "sold out items, offers, anything that matters", "icp": "their ICP if they gave one, else empty", "queries": [{"q": "...", "sub": ""}]}
