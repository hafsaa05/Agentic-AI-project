---
name: array
when: a procedure on one row of values with moving indices: two pointers, sliding window, Kadane, prefix sums, reversing an array, hashing into buckets, sieve of Eratosthenes, counting sort, radix sort
words: two[\s-]pointers?|sliding window|kadane|prefix sum|reverse an array|hash(ing| table| map)|bucket|sieve|eratosthenes|counting sort|radix sort|subarray|palindrome|anagram
---
SKILL CARD: A ROW OF VALUES WITH MOVING INDICES
Layout
- The values are "cell" items in row 0, one per column, at most 10.
- Each index is a "pointer" item in row 1 under the value it points at; a second index that can
  reach the same column goes in row 2. Pointers "move" as the indices change.
- A running result (sum, best so far, window total, count) is a "cell" in row 3 with a "note"
  title beside it, and it is "set" whenever it changes.
- A second structure (hash buckets, an output array, a count array) is another row of cells
  lower down; at most 3 rows of cells in all.
Steps
- Each step moves one pointer or decides one thing, with the real numbers: "sum = 9 > 7, so
  move left on: drop 4, sum = 5".
- The current window or matched part is "active"; a value ruled out is "dim" or "wrong"; a value
  that is final is "done".
- Sieve: for the first prime, cross off its multiples one per step (mark them "dim"); for each
  later prime, cross off all its multiples in one step; mark the primes "done".
- The last step says the result and marks it "done".
