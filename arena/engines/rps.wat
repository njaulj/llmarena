;; RPS Game Engine — WebAssembly Text Format
;;
;; Memory layout:
;;   0: round       (i32)
;;   4: p1_score    (i32)
;;   8: p2_score    (i32)
;;  12: state       (i32) 0=running 1=terminal
;;  16: result      (i32) 0=draw 1=p1 2=p2
;;  20: seed        (i32)
;;  24: p1_action   (i32) 0=rock 1=paper 2=scissors
;;  28: p2_action   (i32)
;;

(module
  (memory (export "memory") 1)

  (func (export "init") (param $seed i32) (result i32)
    i32.const 0  i32.const 1  i32.store       ;; round = 1
    i32.const 4  i32.const 0  i32.store       ;; p1_score = 0
    i32.const 8  i32.const 0  i32.store       ;; p2_score = 0
    i32.const 12 i32.const 0  i32.store       ;; state = 0
    i32.const 16 i32.const 0  i32.store       ;; result = 0
    i32.const 20 local.get $seed i32.store    ;; seed
    i32.const 0
  )

  (func (export "execute") (result i32)
    (local $p1 i32) (local $p2 i32) (local $w i32)

    block $terminal
      i32.const 12 i32.load                    ;; state
      i32.eqz
      br_if $terminal
      i32.const 1
      return
    end $terminal

    i32.const 24 i32.load local.set $p1        ;; p1_action
    i32.const 28 i32.load local.set $p2        ;; p2_action

    local.get $p1
    local.get $p2
    i32.sub
    i32.const 3 i32.add
    i32.const 3 i32.rem_u
    local.set $w                                ;; winner_code

    ;; p1 wins
    block $p1wins
      local.get $w i32.const 1 i32.ne
      br_if $p1wins
      i32.const 4 i32.const 4 i32.load i32.const 1 i32.add i32.store
      i32.const 16 i32.const 1 i32.store
    end $p1wins

    ;; p2 wins
    block $p2wins
      local.get $w i32.const 2 i32.ne
      br_if $p2wins
      i32.const 8 i32.const 8 i32.load i32.const 1 i32.add i32.store
      i32.const 16 i32.const 2 i32.store
    end $p2wins

    ;; draw: nothing changes

    ;; increment round
    i32.const 0 i32.const 0 i32.load i32.const 1 i32.add i32.store

    ;; check terminal: p1_score >= 2
    block $chk1
      i32.const 4 i32.load i32.const 2 i32.lt_s
      br_if $chk1
      i32.const 12 i32.const 1 i32.store
    end $chk1

    ;; p2_score >= 2
    block $chk2
      i32.const 8 i32.load i32.const 2 i32.lt_s
      br_if $chk2
      i32.const 12 i32.const 1 i32.store
    end $chk2

    ;; round >= 4 (max 3 rounds)
    block $chk3
      i32.const 0 i32.load i32.const 4 i32.lt_s
      br_if $chk3
      i32.const 12 i32.const 1 i32.store
    end $chk3

    i32.const 0
  )

  (func (export "set_actions") (param $p1 i32) (param $p2 i32)
    i32.const 24 local.get $p1 i32.store
    i32.const 28 local.get $p2 i32.store
  )

  (func (export "get_round") (result i32)
    i32.const 0 i32.load
  )

  (func (export "get_p1_score") (result i32)
    i32.const 4 i32.load
  )

  (func (export "get_p2_score") (result i32)
    i32.const 8 i32.load
  )

  (func (export "is_terminal") (result i32)
    i32.const 12 i32.load
  )

  (func (export "get_winner") (result i32)
    i32.const 16 i32.load
  )
)
