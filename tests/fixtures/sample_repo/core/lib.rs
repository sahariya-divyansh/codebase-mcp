/// A rate limiter using the token bucket algorithm.
pub struct TokenBucket {
    capacity: u32,
    tokens: u32,
}

impl TokenBucket {
    pub fn new(capacity: u32) -> Self {
        TokenBucket { capacity, tokens: capacity }
    }

    /// Take one token if available.
    pub fn try_acquire(&mut self) -> bool {
        if self.tokens > 0 {
            self.tokens -= 1;
            return true;
        }
        false
    }
}

pub fn make_limiter() -> TokenBucket {
    TokenBucket::new(10)
}
