; Physical skill-style vouchers use the existing atomic AccountTrade unlock.
.386
.model flat, c
.code
EXTERN NativeCoinReward:PROC
EXTERN NativeOtherReward:PROC
EXTERN NativeAppliedReward:PROC
EXTERN NativeInvalidReward:PROC
EXTERN NativeCharacterGet:PROC
EXTERN NativeTownRefresh:PROC
EXTERN NativeBoosterContinue:PROC
EXTERN NativeBoosterDisconnect:PROC

PUBLIC GrantSkillStyle
GrantSkillStyle PROC
    ; Native AppendSpecialReward has validated count; ESI=item, EBX=count,
    ; EDI=AccountTrade, EBP is its own frame. Other reward types are unchanged.
    cmp esi, 821
    jne original_reward
    cmp ebx, 1
    jne invalid_reward
    cmp DWORD PTR [ebp + 0Ch], 0
    jne invalid_reward
    cmp BYTE PTR [edi + 19h], 0
    jne invalid_reward
    mov BYTE PTR [edi + 19h], 1
    mov eax, 1
    jmp NativeAppliedReward
invalid_reward:
    jmp NativeInvalidReward
original_reward:
    cmp esi, 1
    jne other_reward
    jmp NativeCoinReward
other_reward:
    jmp NativeOtherReward
GrantSkillStyle ENDP

ALIGN 4
PUBLIC RefreshSkillStyle
RefreshSkillStyle PROC
    ; Enter only after a successful committed booster and its acknowledgement.
    ; No skill allocations, SP or quickslots are reset by this refresh.
    cmp BYTE PTR [ebp - 163h], 0
    je continue_booster
    pushfd
    pushad
    mov ecx, [edi + 24h]
    movzx edx, WORD PTR [edi + 260h]
    lea eax, [edi + 208h]
    push eax
    push edx
    push DWORD PTR [edi + 7Ch]
    add ecx, 4D78h
    push DWORD PTR [edi + 78h]
    call NativeCharacterGet
    test al, al
    jz failed_refresh
    push 1
    mov ecx, edi
    call NativeTownRefresh
    popad
    popfd
continue_booster:
    mov eax, [ebp - 168h]
    jmp NativeBoosterContinue
failed_refresh:
    popad
    popfd
    jmp NativeBoosterDisconnect
RefreshSkillStyle ENDP
END
