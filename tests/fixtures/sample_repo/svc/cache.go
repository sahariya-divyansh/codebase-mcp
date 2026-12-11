package svc

import "time"

// Cache stores values with a time-to-live.
type Cache struct {
	items map[string]entry
}

type entry struct {
	value   string
	expires time.Time
}

// NewCache builds an empty cache.
func NewCache() *Cache {
	return &Cache{items: map[string]entry{}}
}

// Get returns a value if it has not expired.
func (c *Cache) Get(key string) (string, bool) {
	e, ok := c.items[key]
	if !ok || time.Now().After(e.expires) {
		return "", false
	}
	return e.value, true
}
