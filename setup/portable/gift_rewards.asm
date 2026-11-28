; Copyright (c) 2026 eirros. All rights reserved.
;
; The ACT12 inventory handler has already chosen a reward by weight.
; Expand the IDs reserved for package metadata before it builds the trade.
; The service still validates and commits the whole inventory transaction.

.386
.model flat, c
.code

EXTERN NativeSpecialReward:PROC
EXTERN NativeItemReward:PROC
EXTERN NativeTime:PROC
EXTERN NativeRegularReward:PROC
EXTERN NativeNextReward:PROC
EXTERN NativeInvalidReward:PROC

PUBLIC GrantGiftReward
GrantGiftReward PROC
    ; ESI = selected reward, EDI = session, EBP = handler frame.
    mov eax, [esi]
    sub eax, 70000000h
    jb regular_reward
    call metadata_anchor
metadata_anchor:
    pop ecx
    lea ecx, [ecx + (gift_metadata - metadata_anchor)]
    cmp eax, [ecx]
    jae regular_reward
    lea eax, [eax + eax * 2]
    lea eax, [ecx + eax * 4 + 4]
    mov edx, [eax]
    mov [esi], edx                       ; Acknowledge the real reward ID.
    push DWORD PTR [eax + 8]             ; Avatar ability, or -1.
    push DWORD PTR [eax + 4]             ; Duration in days.
    lea eax, [ebp - 17Ch]                ; Existing account trade.
    push eax
    push DWORD PTR [esp + 4]
    push DWORD PTR [esi + 4]
    mov ecx, [edi + 24h]
    call NativeSpecialReward
    add esp, 12
    cmp eax, 2
    je invalid_special
    test eax, eax
    jne finished_special

    ; Save the vector size as bytes since appending may grow its allocation.
    mov ecx, [ebp - 30h]
    sub ecx, [ebp - 34h]
    push ecx
    xor edx, edx
    xor eax, eax
    cmp DWORD PTR [esp + 4], 0
    je grant_item
    push 0
    call NativeTime
    add esp, 4
    test edx, edx
    js invalid_item
    mov ecx, [esp + 4]
    imul ecx, 86400
    add eax, ecx
    adc edx, 0
grant_item:
    push edx
    push eax
    lea eax, [ebp - 34h]
    push eax
    push DWORD PTR [esi + 4]
    mov edx, [esi]
    mov ecx, [edi + 24h]
    call NativeItemReward
    add esp, 16
    test al, al
    jz invalid_item
    pop eax
    add esp, 4                           ; Duration local.
    pop edx                              ; Selected ability.
    cmp edx, -1
    je next_reward
    add eax, [ebp - 34h]
adjust_ability:
    cmp eax, [ebp - 30h]
    jae next_reward
    cmp BYTE PTR [eax], 1                ; Avatar inventory.
    jne invalid_reward
    mov [eax + 10h], edx
    add eax, 90h
    jmp adjust_ability

invalid_item:
    add esp, 4
invalid_special:
    add esp, 8
invalid_reward:
    jmp NativeInvalidReward
finished_special:
    add esp, 8
next_reward:
    jmp NativeNextReward
regular_reward:
    mov edx, [esi]                       ; Displaced instructions.
    lea eax, [ebp - 17Ch]
    jmp NativeRegularReward
GrantGiftReward ENDP

ALIGN 4
gift_metadata LABEL DWORD
END
